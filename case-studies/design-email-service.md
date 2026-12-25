---
title: Design an email service (mailbox and bulk sending)
category: case-studies
tags: [email, smtp, spf, dkim, dmarc, deliverability, mailbox, queue, case-study]
use_cases:
  - "practice the Gmail or distributed email system design interview question"
  - "build a service that sends transactional and marketing email reliably"
  - "our password reset emails land in spam or arrive late"
  - "handle bounces, complaints and unsubscribes correctly"
status: draft
last_verified: 2026-12-25
sources:
  - https://support.google.com/a/answer/81126
  - https://support.google.com/a/answer/14229414
  - https://www.rfc-editor.org/rfc/rfc9989.html
  - "System Design Interview, Vol. 2 (Alex Xu, Sahn Lam), 2022, ch. 8 'Distributed Email Service'"
---

# Design an email service (mailbox and bulk sending)

## Summary
Email is store-and-forward between organisations that do not trust each other. A mailbox product must never lose a message it accepted, must search years of mail per user, and must filter abuse. A sending product must queue and retry for each destination, prove its identity with SPF, DKIM and DMARC, and protect its reputation by honouring bounces, complaints and unsubscribes. Both share one rule: say "accepted" only after the message is durable. Most companies should build neither the SMTP layer nor the reputation from scratch.

## Key concepts
- **MX record:** the DNS entry that names a domain's receiving servers.
- **SMTP replies:** a 2xx code means the receiver has taken responsibility; 4xx is temporary, so retry later; 5xx is permanent, so stop.
- **Envelope and header:** the envelope sender receives bounces, and the header `From` is what people see. They may differ.
- **SPF:** DNS lists the hosts that may send for the envelope domain. Forwarding breaks it.
- **DKIM:** a signature over chosen headers and the body, checked with a public key in DNS.
- **DMARC:** requires that SPF or DKIM passes *and* aligns with the visible `From` domain, and publishes what to do on failure (`none`, `quarantine`, `reject`). RFC 9989 (2026) replaced the original RFC 7489.
- **Reputation:** receivers score your IP addresses and domains by complaints, invalid recipients and engagement.
- **Suppression list:** addresses you must not send to again after a hard bounce, a complaint or an unsubscribe.

## When to use / scenarios
- **Interview:** agree first which half is wanted, a mailbox like Gmail or a sender like a marketing platform.
- **Real product that must send mail:** build the queue, templates, preferences and suppression, and hand delivery to a provider through a thin adapter ([[design-notification-system]]).
- **When NOT to run your own mail servers:** unless email is the business. New IP addresses have no reputation, and keeping blocklists and abuse under control is continuous work.

## How it works / example

### 1. Requirements
**Functional:** send with attachments; receive, filter, thread, label and search; read on several devices; bulk campaigns; bounce, complaint and unsubscribe handling.
**Non-functional:** no accepted message is lost; password resets within seconds even during a campaign; storage for years; per-user isolation; abuse prevention.

### 2. Estimation (assumptions)
- 100 million users who receive 40 messages of 50 KB a day: 4 billion messages, about 46,000 per second, and 200 TB a day before replication.
- Metadata of 1 KB each: 4 TB a day.
- So bodies belong in cheap object storage, and metadata in a partitioned store.

### 3. API
```
POST /messages   Idempotency-Key: ...   {to, template, data, stream: "transactional"}
GET  /mailboxes/me/threads?label=inbox&cursor=...
POST /events/provider        delivered | bounced | complained   (signed webhook)
POST /unsubscribe/{token}    one-click
```

### 4. Data model
```
message   (user_id PK part, message_id, thread_id, received_at, from, subject, body_ref, flags)
label     (user_id, label, received_at desc, message_id)       one partition per user
blob      content hash -> object storage (attachments stored once)
outbox    (id, recipient, domain, stream, attempt, next_try_at, status)
suppression (tenant, address_hash, reason, scope, created_at)
```
Partition by `user_id`: nearly every read concerns one mailbox. The search index is partitioned the same way ([[search-systems]]).

### 5. Architecture
```
RECEIVE  internet -> MX servers -> size, SPF/DKIM/DMARC, reputation -> durable queue --> "250 OK"
                                      queue -> malware + spam scan -> rules -> store + index -> push
SEND     API -> suppression + limits -> outbox/queue per stream -> scheduler per domain -> SMTP
                                             bounces, complaints -> suppression + sender score
```

### 6. The sending scheduler
Each destination domain needs its own concurrency, rate and back-off, and one slow domain must not hold the rest. A retry must not go to somebody who has since unsubscribed.

```python
import heapq, itertools, random

class Sender:
    """transport(message) -> (SMTP reply code, enhanced status code); time is simulated in seconds."""
    MAX_AGE = {"transactional": 3600, "marketing": 3 * 86400}
    PRIORITY = {"transactional": 0, "marketing": 1}
    BAD_ADDRESS = {"5.1.1", "5.1.2", "5.1.3", "5.1.6", "5.1.10"}   # recipient address is unusable

    def __init__(self, transport, per_domain_gap=1.0, seed=1):
        self.transport, self.gap = transport, per_domain_gap
        self.queues, self.next_slot, self.log = {}, {}, []
        self.suppressed, self.keys = {}, set()
        self.tie, self.rng = itertools.count(), random.Random(seed)

    def submit(self, key, to, stream, now):
        if key in self.keys:
            return "duplicate"
        self.keys.add(key)
        to = to.lower()                                      # one queue and one suppression entry per address
        m = {"key": key, "to": to, "stream": stream, "created": now, "attempt": 0}
        self._push(m, now)
        return "queued"

    def _push(self, m, due):
        domain = m["to"].split("@")[1]
        waiting, _ = self.queues.setdefault(domain, ([], []))    # (by due time, ready by priority)
        heapq.heappush(waiting, (due, next(self.tie), m))

    def suppress(self, address, reason):
        address = address.lower()
        if reason != "unsubscribed" or address not in self.suppressed:   # never weaken a bounce or complaint
            self.suppressed[address] = reason

    def blocked(self, m):
        reason = self.suppressed.get(m["to"])
        return reason in ("hard_bounce", "complaint") or \
               reason == "unsubscribed" and m["stream"] == "marketing"

    def tick(self, now):
        for domain, (waiting, ready) in self.queues.items():
            if now < self.next_slot.get(domain, 0):
                continue
            while waiting and waiting[0][0] <= now:          # each message moves once per attempt
                due, tie, m = heapq.heappop(waiting)
                heapq.heappush(ready, (self.PRIORITY[m["stream"]], due, tie, m))
            while ready and self.blocked(ready[0][-1]):      # checked at send time, not submit
                self.log.append((now, heapq.heappop(ready)[-1]["key"], "suppressed"))
            if not ready:
                continue
            m = heapq.heappop(ready)[-1]
            self.next_slot[domain] = now + self.gap
            code, status = self.transport(m)
            if 200 <= code < 300:
                self.log.append((now, m["key"], "sent"))
            elif code >= 500:
                if status in self.BAD_ADDRESS:               # policy or content rejections fail only this message
                    self.suppress(m["to"], "hard_bounce")
                self.log.append((now, m["key"], "bounced"))
            else:
                m["attempt"] += 1
                wait = min(3600, 60 * 2 ** m["attempt"]) * self.rng.uniform(0.5, 1)
                if now + wait - m["created"] > self.MAX_AGE[m["stream"]]:
                    self.log.append((now, m["key"], "expired"))
                else:
                    self._push(m, now + wait)

tries = {}
def transport(m):
    tries[m["key"]] = tries.get(m["key"], 0) + 1
    if m["to"].startswith("gone@"):
        return 550, "5.1.1"
    if m["key"] == "spammy":
        return 550, "5.7.1"
    if m["to"].endswith("@slow.example"):
        return (451, "4.7.1") if tries[m["key"]] < 3 else (250, "2.0.0")
    return 250, "2.0.0"

s = Sender(transport)
for i in range(50):
    s.submit(f"news-{i}", f"u{i}@big.example", "marketing", 0)
s.submit("reset", "u1@big.example", "transactional", 0)
s.submit("old", "x@slow.example", "marketing", 0)
s.submit("gone", "gone@small.example", "marketing", 0)
assert s.submit("reset", "u1@big.example", "transactional", 0) == "duplicate"
s.submit("spammy", "ann@corp.example", "marketing", 0)
s.submit("ann-reset", "Ann@Corp.example", "transactional", 5)
s.suppress("U7@big.example", "unsubscribed")
s.suppress("u8@big.example", "complaint")
s.suppress("u8@big.example", "unsubscribed")          # must not lift the complaint
s.submit("u8-reset", "u8@big.example", "transactional", 0)
for now in range(0, 2000):
    s.tick(now)
result = {key: (state, at) for at, key, state in s.log}
assert result["reset"] == ("sent", 0)                 # overtakes the campaign
assert result["news-7"][0] == "suppressed" and result["gone"][0] == "bounced"
assert result["u8-reset"][0] == "suppressed"
assert result["old"][0] == "sent" and tries["old"] == 3 and tries["gone"] == 1
assert result["spammy"][0] == "bounced" and result["ann-reset"][0] == "sent"   # content rejection, address still good
print("states:", sorted({state for state, _ in result.values()}))
```

In production the queue is durable, workers take leases, and `next_try_at` is an indexed column or a delayed queue ([[background-jobs-and-queues]]).

### 7. Deliverability rules
Google requires SPF or DKIM from all senders to Gmail, and SPF, DKIM and DMARC plus one-click unsubscribe for marketing mail from bulk senders. In practice:
- Use separate subdomains and IP pools for transactional and marketing mail.
- Raise volume slowly on new addresses. Stop a campaign automatically when complaints or bounces rise.
- Move DMARC from `none` to `quarantine` to `reject` while you read the aggregate reports and fix forgotten senders.
- Confirm subscriptions by email, and remove addresses that never react.

## Trade-offs
- **Shared or dedicated IP addresses:** shared ones come with a reputation and with neighbours; dedicated ones need steady volume to stay warm.
- **Reject or accept and filter:** rejecting during the SMTP session informs an honest sender; accepting and hiding in spam gives attackers less feedback.
- **Push or pull for clients:** push saves battery and needs persistent connections or a mobile push service.
- **Deduplicated attachments:** save storage; deletion then needs reference counting, and content scans must cover the shared copy.

## Gotchas
- Answering 250 before the message is on durable storage loses mail in a crash, and no sender will retry.
- A timeout after sending the body leaves the result unknown. The retry may create a duplicate; keep the same `Message-ID`.
- Treating every 5xx as "address does not exist". Some mean policy or content; read the enhanced status code.
- Sending bounce messages to forged senders makes you a spam source. Reject during the session instead.
- User text in headers allows header injection. Strip line breaks.
- Link scanners open every link, so an unsubscribe or login that acts on `GET` triggers by itself. Require `POST`.
- Remote images and HTML in received mail track and attack readers. Sanitise and proxy them ([[browser-security-cors-csp-headers]]).

## Related
- [[design-notification-system]] - email as one of several channels
- [[dns]] - MX, SPF, DKIM and DMARC records
- [[message-queues-and-streams]] - durable queues and retries
- [[webhooks]] - receiving delivery events
- [[blob-object-storage]] - bodies and attachments

## References
- Google, Email sender guidelines: https://support.google.com/a/answer/81126
- Google, Email sender guidelines FAQ: https://support.google.com/a/answer/14229414
- RFC 9989, DMARC: https://www.rfc-editor.org/rfc/rfc9989.html
- Alex Xu and Sahn Lam, *System Design Interview, Vol. 2* (2022)
