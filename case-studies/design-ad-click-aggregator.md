---
title: Design an ad click aggregator
category: case-studies
tags: [ad-clicks, stream-aggregation, event-time, watermark, late-events, deduplication, kafka, flink, olap, reconciliation, system-design-interview]
use_cases:
  - "count clicks per campaign per minute in near real time"
  - "aggregate a high-volume event stream correctly despite duplicates and late events"
  - "build usage metering or billing from events"
  - "serve an analytics dashboard over billions of events"
status: stable
last_verified: 2026-12-24
sources:
  - https://research.google/pubs/photon-fault-tolerant-and-scalable-joining-of-continuous-data-streams/
  - https://www.vldb.org/pvldb/vol8/p1792-Akidau.pdf
  - https://nightlies.apache.org/flink/flink-docs-stable/docs/concepts/time/
  - https://kafka.apache.org/documentation/
---

# Design an ad click aggregator

## Summary
Every ad click is redirected to the advertiser, recorded, and counted per ad and minute for dashboards and billing. The volume is large, but the difficulty is correctness: clicks arrive twice, late and in bursts, and the totals become invoices. The design keeps an immutable log of raw clicks, a streaming job that aggregates by event time with deduplication, an analytical store for queries, and a batch reconciliation that has the last word. The same shape fits usage metering, page analytics and IoT counts.

## Key concepts
- **Event time vs processing time:** when the click happened vs when we saw it. Bill by event time.
- **Tumbling window:** fixed, non-overlapping buckets, here one minute.
- **Watermark:** the job's estimate that no events older than time T are still to come; it decides when a window is emitted.
- **Allowed lateness:** how long after that a window may still be corrected. Later events go to a side output, not to the bin.
- **Deduplication key:** an id created once per ad impression, so a double click or a retry counts once.
- **Idempotent sink:** writing a window's result again replaces it, and does not add to it.
- **Reconciliation:** recompute from raw data and compare with the streamed result.

## When to use / scenarios
- Ads, usage-based billing, API metering, product analytics, telemetry.
- When NOT: a few hundred events per second. Insert into Postgres with a unique key and aggregate with a scheduled query. For monitoring metrics, see [[design-metrics-logging-pipeline]]. For the general choice of batch vs stream, see [[batch-and-stream-processing]].

## How it works / example
**1. Requirements.** Redirect the user quickly (p99 under 100 ms) and never lose a click; per-minute counts per ad visible within about a minute; filter by campaign, country and device; two years of history; billing totals that can be reproduced.

**2. Estimate** (assumptions, see [[back-of-envelope-estimation]]). 1 billion clicks a day is about 12k/s on average and 60k/s at a 5x peak. At 500 bytes each: 500 GB a day raw, before compression. 2 M active ads x 1,440 minutes would be 2.9 billion rows a day at worst, but most ad-minutes have no clicks and produce no row.

**3. Architecture**
```
browser -> click service --302--> advertiser
              | append, wait for the acknowledgement, then redirect
              v
        log (Kafka, keyed by ad_id) ----> object storage: raw clicks (Parquet), kept for years
              |                                   |
              v                                   v nightly
        stream job: dedupe, window,         batch recount -> compare -> correct
        aggregate per ad+minute                   |
              |  upsert (ad, minute, dims)        |
              v                                   v
             OLAP store (ClickHouse, Druid, Pinot) <- dashboard and billing API
```

**4. Click path.** The server issues a signed `impression_id` when the ad is shown. `GET /click?imp=...&sig=...` verifies the signature, appends the event and redirects. The target URL comes from the ad record, never from the query string, which would be an open redirect.

**5. The aggregation**, with duplicates, disorder and lateness:

```python
import heapq
from collections import Counter, defaultdict

class Aggregator:
    def __init__(self, sink, disorder=10, lateness=120):
        self.sink, self.disorder, self.lateness = sink, disorder, lateness
        self.windows = defaultdict(set)                  # (ad, minute) -> impression ids
        self.counted = {}                                # impression id -> the minute it was counted in
        self.max_seen, self.side_output, self.dirty = 0, [], set()
        self.to_emit, self.to_close = [], []             # heaps of (minute, ad): earliest window first

    def on_click(self, imp, ad, ts):
        minute = ts // 60 * 60
        if minute + 60 + self.lateness <= self.max_seen - self.disorder:
            self.side_output.append((imp, ad, ts))       # too late: the nightly batch picks it up
            return
        if self.counted.setdefault(imp, minute) != minute:
            return                                       # second click fell in another minute: already counted
        if (ad, minute) not in self.windows:
            heapq.heappush(self.to_close, (minute, ad))
        self.windows[ad, minute].add(imp)                # a set, so duplicates vanish
        if (ad, minute) not in self.dirty:
            self.dirty.add((ad, minute))
            heapq.heappush(self.to_emit, (minute, ad))
        self.max_seen = max(self.max_seen, ts)
        self.emit()

    def emit(self):
        watermark = self.max_seen - self.disorder
        while self.to_emit and self.to_emit[0][0] + 60 <= watermark:   # looks only at windows that are due
            minute, ad = heapq.heappop(self.to_emit)
            self.sink[ad, minute] = len(self.windows[ad, minute])      # overwrite, so a replay is harmless
            self.dirty.discard((ad, minute))
        while self.to_close and self.to_close[0][0] + 60 + self.lateness <= watermark:
            minute, ad = heapq.heappop(self.to_close)
            for imp in self.windows.pop((ad, minute)):   # state stays bounded
                self.counted.pop(imp, None)

clicks = [("i1", "ad1", 5), ("i2", "ad1", 50), ("i1", "ad1", 6),   # i1 twice
          ("i2", "ad1", 65),                                       # i2 again, in the next minute
          ("i3", "ad1", 75), ("i4", "ad1", 58),                    # i4 is out of order
          ("i5", "ad1", 130), ("i6", "ad1", 59),                   # i6 is late but allowed: corrects minute 0
          ("i7", "ad1", 400), ("i8", "ad1", 30)]                   # i8 is too late

def run():
    sink = {}
    job = Aggregator(sink)
    for c in clicks:
        job.on_click(*c)
    return sink, job

sink, job = run()
assert sink["ad1", 0] == 4                               # i1, i2, i4, i6
assert sink["ad1", 60] == 1
assert job.side_output == [("i8", "ad1", 30)]
assert run()[0] == sink                                  # replaying the log gives the same result

first = {}                                               # reconciliation from the raw log: earliest click counts
for imp, ad, ts in clicks:
    first[imp] = min(first.get(imp, (ts, ad)), (ts, ad))
raw = Counter((ad, ts // 60 * 60) for ts, ad in first.values())
assert {k: n for k, n in raw.items() if k in sink and n != sink[k]} == {("ad1", 0): 5}
print("streamed:", sink)
```

The final check is the reason to keep raw data: reconciliation finds the one click that streaming had to drop. The job forgets an impression when its window closes, so a repeat after the allowed lateness is counted again until the batch corrects it.

**6. Exactly-once in effect.** The stream processor checkpoints its state and log offsets together; after a crash it rewinds and recomputes, and the upsert overwrites the same rows ([[idempotency-and-exactly-once]]).

**7. Hot ads.** One viral ad overloads the partition of its key. Split the key (`ad_id#0..15`), aggregate partially, then combine. Deduplication must still see all copies of one impression, so derive the suffix from the impression id.

**8. Fraud.** Filter obvious bots inline; run slower detection afterwards, and issue corrections as separate adjustment records rather than editing history.

**9. Queries.** Store per-minute rows and roll up to hour and day. Counts add up across rollups; unique users do not, so keep a HyperLogLog sketch per bucket ([[probabilistic-data-structures]]).

## Trade-offs
- **Stream plus batch vs stream only:** a second path doubles logic and gives an independent check. With a replayable log one code base can do both, by re-running history through the same job.
- **Longer lateness vs state size:** more complete numbers cost memory and postpone final results.
- **Acknowledge before or after the redirect:** waiting for the log write adds a few milliseconds and loses nothing; redirecting first is faster and loses clicks in a crash.
- **Pre-aggregate vs store raw in the OLAP store:** pre-aggregation is cheap and only answers planned questions; raw rows answer anything and cost far more.

## Gotchas
- Aggregating by arrival time moves clicks to the wrong minute, or the wrong invoice, after any outage.
- One idle partition holds back the watermark for the whole job. Configure idleness detection.
- A client clock in the future pushes the watermark ahead and makes good events "late". Stamp the time on the server.
- `count = count + 1` in the sink double counts on every replay.
- A deduplication window shorter than the replay window lets old duplicates back in.
- Showing provisional figures as final. Label recent data as preliminary until it is reconciled.
- Click ids tied to people are personal data; apply retention and deletion to the raw store as well ([[privacy-and-pii-handling]]).

## Related
- [[batch-and-stream-processing]] - windows, watermarks and delivery semantics.
- [[message-queues-and-streams]] - partitioning and replay.
- [[data-warehousing-and-olap]] - the serving store.
- [[idempotency-and-exactly-once]] - deduplication and idempotent writes.
- [[design-metrics-logging-pipeline]] - a similar pipeline where loss is acceptable.
- [[system-design-interview-framework]] - the method used here.

## References
- Ananthanarayanan et al., "Photon: Fault-tolerant and Scalable Joining of Continuous Data Streams" (SIGMOD 2013).
- Akidau et al., "The Dataflow Model" (VLDB 2015).
- Apache Flink documentation, "Timely Stream Processing"; Apache Kafka documentation.
