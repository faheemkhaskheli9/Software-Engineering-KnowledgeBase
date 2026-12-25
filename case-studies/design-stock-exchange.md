---
title: Design a stock exchange (order matching engine)
category: case-studies
tags: [stock-exchange, matching-engine, order-book, low-latency, event-sourcing, determinism, sequencer, case-study]
use_cases:
  - "practice the stock exchange system design interview question"
  - "design a matching engine with price-time priority"
  - "build an order book for a marketplace, crypto venue or energy auction"
  - "keep a very fast in-memory system recoverable after a crash"
status: draft
last_verified: 2026-12-25
sources:
  - https://www.martinfowler.com/articles/lmax.html
  - https://databento.com/blog/cme-matching-algorithms-explained
  - https://cmegroupclientsite.atlassian.net/wiki/spaces/EPICSANDBOX/pages/457218479/Supported+Matching+Algorithms
  - "System Design Interview, Vol. 2 (Alex Xu, Sahn Lam), 2022, ch. 13 'Stock Exchange'"
---

# Design a stock exchange (order matching engine)

## Summary
An exchange accepts buy and sell orders, matches them by fair and published rules, and reports trades and prices. The core is a deterministic, single-threaded matching engine for each group of symbols, holding its order book in memory. A sequencer gives every input a number and records it in a replicated log before results are released. Replaying the log rebuilds the exact state, so durability comes from the log and speed from memory. Everything else (gateways, risk checks, market data, clearing) hangs off that ordered stream.

## Key concepts
- **Limit order:** buy or sell at a given price or better. **Market order:** take whatever the book offers now.
- **Order book:** resting orders for one symbol. The best bid is the highest buy price, the best ask the lowest sell price, and the gap is the spread.
- **Price-time priority (FIFO):** the best price first, then the earliest order at that price. On CME, for example, raising the quantity or changing the price loses the place in the queue. **Pro-rata** rules, used for some products, share a fill by order size.
- **Sequencer:** the single point that decides the order of all inputs. Fairness and recovery both depend on it.
- **Determinism:** the same input sequence always gives the same output, so a replica that processes the same log is a hot standby.
- **Market data:** the public stream of trades and book changes, derived from engine output.
- **Clearing and settlement:** the later exchange of money and securities, outside the fast path.

## When to use / scenarios
Use this design for venues that match in real time under strict ordering: securities, crypto, betting exchanges, advertising or energy auctions. Its core ideas (one writer, an in-memory model, a replicated log) also suit game servers and booking engines with one hot resource.
**When NOT to:** a shop or a normal marketplace has no contest for microseconds. A relational database with transactions ([[transactions-and-isolation-levels]]) is far simpler and fast enough.

## How it works / example

### 1. Requirements
**Functional:** place, cancel and amend orders; match; report executions to both sides; publish market data; check limits before trading; halt a symbol.
**Non-functional:** strict fairness by arrival order; no lost or duplicated order; very low and *predictable* latency; recovery in seconds; a complete audit trail ([[audit-logs-and-temporal-data]]).

### 2. Estimation (assumptions)
- 100 million order messages in a 6.5-hour session: 100e6 / 23,400 s, about 4,300 per second on average.
- Opening and news peaks of 50 times average: about 215,000 per second.
- 100 bytes each: about 10 GB of input log per day.
- For scale: Fowler's article reports that LMAX's single-threaded business logic processor handled 6 million orders per second. One core per symbol group is therefore plausible, and symbols give natural sharding.

### 3. API
```
NewOrder(client_order_id, symbol, side, type, price?, quantity, time_in_force)
Cancel(client_order_id)      Amend(client_order_id, new_price?, new_quantity?)
-> Accepted | Rejected(reason) | Fill(price, quantity, trade_id) | Cancelled
```
Institutions use long-lived binary or FIX sessions with sequence numbers. Retail apps use REST and WebSocket through a broker. `client_order_id` makes retries safe ([[idempotency-and-exactly-once]]).

### 4. Architecture
```
 clients -> gateways (auth, throttle, parse) -> risk check -> sequencer
                                                                 |  numbered input log
                         +---------------------------------------+-----------------+
                         v                                       v                 v
                 matching engine (primary)               engine (standby)      archive
                         | numbered output events
          +--------------+-------------+------------------+
          v                            v                  v
  execution reports              market data feed    clearing, surveillance, reporting
```
- **Critical path:** no database call, no lock and no allocation it can avoid. The log is written to replicas' memory or a fast disk in batches.
- **Prices are integers** in ticks, never floating point ([[floating-point-and-money]]).
- **Order book structure:** price levels held in a sorted structure or an array indexed by tick, a FIFO queue at each level, and a hash map from order ID to node, so cancel is O(1). Cancels are very common.

### 5. Matching engine with replay

```python
from collections import deque
from bisect import insort

class Book:
    def __init__(self):
        self.levels = {"buy": {}, "sell": {}}       # price in ticks -> deque of order ids
        self.prices = {"buy": [], "sell": []}       # sorted keys: best is prices[side][0]
        self.orders = {}                            # id -> [side, price, open quantity]
        self.last_seq = 0

    def _key(self, side, price):
        return -price if side == "buy" else price

    def _drop_level(self, side, price):
        del self.levels[side][price]
        self.prices[side].remove(self._key(side, price))

    def apply(self, seq, msg):
        if seq != self.last_seq + 1:
            raise RuntimeError(f"gap: expected {self.last_seq + 1}, got {seq}")
        self.last_seq = seq
        return self.cancel(msg["id"]) if msg["op"] == "cancel" else self.new(**msg)

    def new(self, op, id, side, price, qty):
        if id in self.orders or qty <= 0:
            return [("rejected", id)]
        other, events = ("sell" if side == "buy" else "buy"), []
        while qty and self.prices[other]:
            best = abs(self.prices[other][0])
            if (best > price) if side == "buy" else (best < price):
                break
            queue = self.levels[other][best]
            resting = self.orders[queue[0]]
            traded = min(qty, resting[2])
            events.append(("trade", queue[0], id, best, traded))    # at the resting price
            qty -= traded
            resting[2] -= traded
            if resting[2] == 0:
                del self.orders[queue.popleft()]
                if not queue:
                    self._drop_level(other, best)
        if qty:
            if price not in self.levels[side]:
                self.levels[side][price] = deque()
                insort(self.prices[side], self._key(side, price))
            self.levels[side][price].append(id)
            self.orders[id] = [side, price, qty]
            events.append(("resting", id, price, qty))
        return events

    def cancel(self, id):
        if id not in self.orders:
            return [("rejected", id)]               # already filled: a normal race
        side, price, _ = self.orders.pop(id)
        self.levels[side][price].remove(id)         # a linked list makes this O(1)
        if not self.levels[side][price]:
            self._drop_level(side, price)
        return [("cancelled", id)]

def order(id, side, price, qty):
    return {"op": "new", "id": id, "side": side, "price": price, "qty": qty}

log = [order("a", "sell", 101, 5), order("b", "sell", 100, 5), order("c", "sell", 100, 5),
       order("d", "buy", 101, 12), {"op": "cancel", "id": "b"}, order("e", "buy", 99, 1)]
primary = Book()
out = [primary.apply(i, m) for i, m in enumerate(log, 1)]
assert out[3] == [("trade", "b", "d", 100, 5), ("trade", "c", "d", 100, 5),
                  ("trade", "a", "d", 101, 2)]      # best price, then earliest
assert out[4] == [("rejected", "b")]                # cancel arrived after the fill
standby = Book()
assert [standby.apply(i, m) for i, m in enumerate(log, 1)] == out
assert standby.orders == primary.orders             # replay gives identical state
print(primary.orders)
```

### 6. Failure and recovery
- **Engine crash:** the standby has processed the same log. It takes over after it reaches the last sequence number, and the old primary must be fenced off first ([[distributed-locks-and-leader-election]]).
- **Restart:** load the latest snapshot and replay the log after it.
- **Poison input:** a message that crashes the primary also crashes the standby. Validate at the gateway, and be able to skip one sequence number under supervision.
- **Lost market data packet:** consumers see a gap in the numbers and ask for a snapshot or a retransmission.
- **Client disconnects:** cancel-on-disconnect, if the client chose it.

### 7. Scaling
Partition by symbol, moving busy symbols to their own engine. Orders that depend on several symbols (spreads) then need co-location or a separate product book. Market data has far more readers than writers: send full detail to a few and conflated snapshots to the rest.

## Trade-offs
- **One thread or many:** a single writer needs no locks and is deterministic; its limit is one core per book.
- **Synchronous or asynchronous replication:** waiting for a replica costs latency; not waiting can lose accepted orders. An exchange waits.
- **Continuous matching or batch auctions:** continuous rewards speed; frequent auctions remove the race for microseconds and delay each trade.
- **Kernel bypass, special hardware and garbage-free code** reduce tail latency and raise the cost of every change. Use them only when measured need justifies it.

## Gotchas
- Reading the clock, random numbers or hash iteration order inside the engine breaks replay. Put the time into the sequenced message.
- Publishing a fill before the input is durable, then failing over to a replica that never saw it.
- Showing market data to some participants before others.
- Averages hide the garbage-collection pause. Track p99.9 and the maximum.
- Deploying new matching logic in the middle of a log: old inputs must replay under old rules, so make version changes sequenced events.
- Missing safety limits: price bands, maximum order size, message throttles, and a kill switch.
- Self-trades between orders of the same owner need an explicit prevention rule.

## Related
- [[cqrs-and-event-sourcing]] - the log as source of truth and derived views
- [[design-ad-click-aggregator]] - another high-volume ordered stream
- [[design-payment-system]] - money movement after the trade
- [[consensus-raft-paxos]] - replicating the input log
- [[memory-and-performance]] - latency, throughput and allocation costs

## References
- Martin Fowler, The LMAX Architecture: https://www.martinfowler.com/articles/lmax.html
- Databento, CME matching algorithms explained: https://databento.com/blog/cme-matching-algorithms-explained
- CME Group, Supported matching algorithms: https://cmegroupclientsite.atlassian.net/wiki/spaces/EPICSANDBOX/pages/457218479/Supported+Matching+Algorithms
- Alex Xu and Sahn Lam, *System Design Interview, Vol. 2* (2022)
