---
title: Webhooks
category: apis
tags: [webhooks, callbacks, hmac, signatures, retries, idempotency, event-delivery, at-least-once]
use_cases:
  - "notify customers' servers when an order or payment changes state"
  - "receive and verify Stripe or GitHub style webhook events safely"
  - "retry failed webhook deliveries without flooding a broken endpoint"
  - "avoid processing the same webhook event twice"
status: stable
last_verified: 2026-12-24
sources:
  - https://www.standardwebhooks.com/
  - https://github.com/standard-webhooks/standard-webhooks/blob/main/spec/standard-webhooks.md
  - https://docs.stripe.com/webhooks
  - https://docs.github.com/en/webhooks/using-webhooks/handling-failed-webhook-deliveries
  - https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks
  - https://www.rfc-editor.org/rfc/rfc2104
---

# Webhooks

## Summary
A webhook is an HTTP callback: when something happens in system A, A sends an HTTP POST with an event payload to a URL registered by system B. It replaces polling with push notifications. Delivery is at-least-once over an unreliable network, so both sides must handle retries, duplicates, out-of-order events, and verify authenticity.

## Key concepts
- **Producer (sender)** stores subscriptions (URL, secret, event types), enqueues events, delivers with retries. **Consumer (receiver)** exposes an endpoint, verifies, acknowledges quickly, processes asynchronously.
- **Signature**: HMAC (RFC 2104) of the raw body (plus timestamp) with a per-endpoint secret, sent in a header; receiver recomputes and compares in constant time.
- **Replay protection**: include a timestamp in the signed content and reject old ones (for example older than 5 minutes).
- **Event id**: a unique id per event; receivers dedupe on it.
- **At-least-once delivery**: any 2xx is success; everything else (timeouts, connection errors, 3xx, 4xx, 5xx) is a failure to retry, except `410 Gone`, which should disable the endpoint. Policies differ: Stripe retries for up to three days, GitHub does not automatically redeliver at all, so receivers must fetch and redeliver missed events.
- **Retry schedule**: exponential backoff with jitter over hours or days; then disable the endpoint and notify the owner.
- **Thin vs fat events**: thin events carry ids and the consumer fetches current state; fat events carry the full resource snapshot.
- **Ordering**: not guaranteed; include a version, sequence or timestamp so receivers can ignore stale events.
- Related spec: Standard Webhooks (headers `webhook-id`, `webhook-timestamp`, `webhook-signature`). The signature is `v1,` plus the base64 HMAC-SHA256 of `id.timestamp.body`; the header may hold several, space separated, during secret rotation.

## When to use / scenarios
- Third parties need near-real-time notice of state changes: payments, shipments, repository pushes, form submissions.
- Long-running operations started through an API that complete later (see [[rest-api-design]], 202 Accepted pattern).
- Prefer polling for very low event volume or when the consumer cannot expose a public endpoint; prefer queues/streams for internal, high-throughput, ordered messaging (see [[message-queues-and-streams]]).
- Prefer SSE or WebSockets for live UI updates in a browser (see [[realtime-websockets-sse]]).
- Do NOT rely on webhooks as the only source of truth: provide a way to list or re-fetch events so consumers can reconcile missed ones.

## How it works / example
Flow:
```
event occurs -> producer writes event + delivery rows (same DB transaction, outbox)
             -> worker POSTs to each subscriber with signature
             -> 2xx: mark delivered | else: schedule retry (backoff + jitter) | give up: disable + alert
```

Sending a signed webhook (Python):
```python
import base64, hmac, hashlib, json, time, uuid, requests

def new_event_id() -> str:         # call once per event and store it with the event
    return f"evt_{uuid.uuid4().hex}"

def send(url: str, secret: bytes, msg_id: str, event_type: str, created: int, data: dict):
    ts = str(int(time.time()))     # new for every attempt; msg_id and created stay the same on retries
    body = json.dumps({"id": msg_id, "type": event_type, "created": created, "data": data},
                      separators=(",", ":"))
    mac = hmac.new(secret, f"{msg_id}.{ts}.{body}".encode(), hashlib.sha256).digest()
    sig = base64.b64encode(mac).decode()
    return requests.post(url, data=body, timeout=10, allow_redirects=False, headers={
        "Content-Type": "application/json",
        "Webhook-Id": msg_id, "Webhook-Timestamp": ts, "Webhook-Signature": f"v1,{sig}",
    })
```

Receiving: verify raw body, dedupe, enqueue, return 2xx fast (Python/FastAPI):
```python
import base64, hmac, hashlib, time
from fastapi import FastAPI, Request, HTTPException

app = FastAPI()
SECRET = b"demo-signing-key"   # per endpoint, from a secrets manager; base64-decode the part after "whsec_"
processed: set[str] = set()    # production: table with UNIQUE(event_id)

@app.post("/hooks/shop")
async def hook(request: Request):
    raw = await request.body()                     # verify the RAW bytes, not re-serialised JSON
    msg_id = request.headers["Webhook-Id"]
    ts = request.headers["Webhook-Timestamp"]
    if abs(time.time() - int(ts)) > 300:
        raise HTTPException(400, "timestamp too old")
    mac = hmac.new(SECRET, f"{msg_id}.{ts}.".encode() + raw, hashlib.sha256).digest()
    expected = b"v1," + base64.b64encode(mac)
    given = request.headers["Webhook-Signature"].split()   # several while a secret rotates
    if not any(hmac.compare_digest(expected, g.encode()) for g in given):
        raise HTTPException(401, "bad signature")
    if msg_id in processed:
        return {"status": "duplicate"}              # still 2xx so the sender stops retrying
    # enqueue(raw) for a background worker; do the heavy work off the request path
    processed.add(msg_id)      # only after the enqueue succeeded (or in one transaction), else a retry is dropped
    return {"status": "accepted"}
```

Backoff sketch for the sender: delays of roughly 1 min, 5 min, 30 min, 2 h, 8 h, 24 h with random jitter; stop after a documented window (for example 3 days) and surface failed deliveries in a dashboard with a manual "resend" button.

## Trade-offs
- **Push vs poll**: push is timely and cheap at low volume; polling is simpler for consumers and naturally rate-controlled.
- **Thin vs fat payloads**: thin avoids stale data and leaking sensitive fields, but forces a callback request; fat saves round trips but can arrive out of order and expands your contract.
- **Per-endpoint secret vs shared secret**: per-endpoint limits blast radius and allows rotation.
- **Strict retries vs endpoint protection**: aggressive retry floods struggling consumers; back off and disable.
- **Ordering guarantees**: per-resource ordering needs serialised delivery queues, at the cost of head-of-line blocking; usually send unordered with version fields.
- **Own it vs buy it**: services like Svix or Hookdeck handle delivery, retries and portals; building your own is straightforward but ongoing work.

## Gotchas
- Verifying a signature on parsed-then-re-serialised JSON fails; use the exact raw bytes.
- Using `==` instead of constant-time comparison leaks timing information.
- Doing slow work before responding causes timeouts, which cause retries, which cause duplicates.
- Returning 4xx/5xx for "already processed" events creates endless retry loops; return 2xx.
- SSRF: when users register arbitrary URLs, the sender can be pointed at internal addresses (cloud metadata IPs, localhost). Resolve and block private ranges, disallow redirects, enforce HTTPS and timeouts (see [[owasp-top-10]]).
- Secrets in URLs or logs: log event ids, not bodies containing PII; rotate secrets with an overlap period supporting two active secrets.
- Out-of-order delivery: "updated" arriving before "created" must not break the consumer.
- Missed events during consumer downtime: provide an events list API to backfill.
- Duplicate processing without idempotent handlers (see [[idempotency-and-exactly-once]]); dedupe with a unique constraint rather than an in-memory set.
- Enqueue webhook rows in the same transaction as the state change (outbox) so you never emit an event for a rolled-back change or lose one on a crash.

## Related
- [[idempotency-and-exactly-once]] - receivers must tolerate duplicates
- [[rest-api-design]] - webhooks complement request/response APIs for async results
- [[long-running-operations]] - the 202 + status-resource pattern webhooks often notify about
- [[message-queues-and-streams]] - internal equivalent with stronger ordering and consumer-pull semantics
- [[resilience-patterns]] - backoff, jitter, and circuit breaking for deliveries
- [[design-notification-system]] - delivery pipelines face the same retry and dedupe issues
- [[owasp-top-10]] - SSRF and signature verification pitfalls
- [[asyncapi-and-event-contracts]] - a standard envelope and a machine-readable description

## References
- Standard Webhooks specification: https://www.standardwebhooks.com/
- Stripe webhooks documentation: https://docs.stripe.com/webhooks
- GitHub webhook best practices: https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks
- RFC 2104 HMAC: https://www.rfc-editor.org/rfc/rfc2104
