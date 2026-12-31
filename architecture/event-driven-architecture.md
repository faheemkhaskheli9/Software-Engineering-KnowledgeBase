---
title: Event-driven architecture
category: architecture
tags: [events, pub-sub, choreography, orchestration, outbox, async, eventual-consistency]
use_cases:
  - "decouple order placement from email, inventory and analytics so adding a consumer needs no change to the producer"
  - "react to changes in one service from several others without synchronous calls"
  - "publish database changes reliably to a message broker without losing or duplicating them"
  - "decide between choreography and orchestration for a multi-step workflow"
status: draft
last_verified: 2026-12-31
sources:
  - https://martinfowler.com/articles/201701-event-driven.html
  - https://microservices.io/patterns/data/transactional-outbox.html
  - https://www.enterpriseintegrationpatterns.com/
  - https://www.oreilly.com/library/view/designing-data-intensive-applications/9781491903063/
  - https://www.oreilly.com/library/view/building-event-driven-microservices/9781492057888/
  - https://debezium.io/documentation/reference/stable/transformations/outbox-event-router.html
---

# Event-driven architecture

## Summary
In an event-driven architecture, components communicate by publishing events (facts about something that happened) to a broker, and interested components react asynchronously. Producers do not know their consumers, so you can add behavior without modifying the source. The price is eventual consistency, harder tracing, and a new class of failure: duplicate, lost, and out-of-order messages.

## Key concepts
- **Event vs command vs query.** Event: past-tense fact, many consumers (`OrderPlaced`). Command: request for one handler to do something (`ChargeCard`). Query: read request. Mixing them up produces hidden coupling.
- **Event notification** (thin: id only, consumers call back), **event-carried state transfer** (fat: consumers keep a local copy, no callback), **event sourcing** (events are the source of truth; see [[cqrs-and-event-sourcing]]).
- **Choreography.** Each service reacts to events and emits its own; no central coordinator. **Orchestration.** A coordinator (saga orchestrator, workflow engine) tells participants what to do. See [[distributed-transactions-and-sagas]].
- **Delivery semantics.** Brokers typically give at-least-once; consumers must be idempotent ([[idempotency-and-exactly-once]]).
- **Ordering.** Usually guaranteed only within a partition/key; choose the partition key per entity.
- **Transactional outbox.** Write the event to an outbox table in the same DB transaction as the state change; a relay publishes it. Solves the dual-write problem.
- **Schema evolution.** Events are a public contract; version them and prefer additive changes ([[api-versioning-and-evolution]]).

## When to use / scenarios
- One action triggers several independent side effects (notifications, search indexing, analytics, cache invalidation).
- Producers and consumers scale or fail independently; you need buffering for bursts ([[message-queues-and-streams]]).
- Integrating bounded contexts ([[domain-driven-design]]) without temporal coupling.
- Audit/streaming use cases where a durable log of facts is valuable.

When NOT:
- You need an immediate answer to the caller (validate this card now): use a synchronous call.
- Simple app with one database: a function call or in-process event bus is enough.
- Strict cross-entity consistency in a single step: use a local transaction.

## How it works / example
```
 Service A (orders)                         Broker                  Consumers
 +------------------+   1 tx: row + outbox   +---------+  OrderPlaced  +-> email
 | business tx      |---------------------->|  topic  |-------------->+-> inventory
 | outbox table     |   2 relay publishes    | orders  |               +-> analytics
 +------------------+------(poll/CDC)------->+---------+
```

Transactional outbox with an idempotent consumer (SQLite for a runnable demo):

```python
import json
import sqlite3

db = sqlite3.connect(":memory:")
db.executescript("""
create table orders(id text primary key, total int);
create table outbox(id text primary key, topic text, payload text, sent int default 0);
create table processed(event_id text primary key);
create table totals(order_id text primary key, amount int);
""")

def place_order(order_id, total):
    with db:
        db.execute("insert into orders values (?,?)", (order_id, total))
        evt = {"type": "OrderPlaced", "order_id": order_id, "total": total}
        db.execute("insert into outbox(id,topic,payload) values (?,?,?)",
                   ("OrderPlaced:" + order_id, "orders", json.dumps(evt)))

def relay(publish, lose_ack=False):
    rows = db.execute("select id, topic, payload from outbox where sent=0 order by rowid").fetchall()
    for event_id, topic, payload in rows:
        publish(topic, event_id, payload)
        if lose_ack:
            raise TimeoutError("published but not marked sent")
        with db:
            db.execute("update outbox set sent=1 where id=?", (event_id,))

def consume(event_id, payload, fail=False):
    evt = json.loads(payload)
    with db:
        cur = db.execute("insert into processed values (?) on conflict do nothing", (event_id,))
        if cur.rowcount == 1:
            db.execute("insert into totals values (?,?)", (evt["order_id"], evt["total"]))
            if fail:
                raise RuntimeError("crash before consumer transaction commits")

place_order("o1", 500)
publish = lambda topic, event_id, payload: consume(event_id, payload)
try:
    relay(lambda t, i, p: consume(i, p, fail=True))
except RuntimeError:
    pass
assert db.execute("select count(*) from processed").fetchone()[0] == 0
assert db.execute("select count(*) from totals").fetchone()[0] == 0
try:
    relay(publish, lose_ack=True)
except TimeoutError:
    pass
relay(publish)  # duplicate delivery after lost relay acknowledgement
assert db.execute("select * from totals").fetchall() == [("o1", 500)]
assert db.execute("select sent from outbox").fetchone()[0] == 1
```

Choreography vs orchestration quick guide: two or three steps with simple compensation, choreography; long workflows with branching, timeouts and visibility needs, orchestration (a state machine or workflow engine).

### Event contracts for agent systems

An agent's proposal is not a business fact. Publish domain events only after
the authoritative state transition commits (e.g. ActionApproved, ActionApplied).
Carry a unique event ID, tenant scope, aggregate ID and version, schema version,
correlation/causation IDs and trace context. Never put raw prompts, credentials
or sensitive tool outputs in a broadly subscribed event. Use access-controlled
references if recipients need evidence.

A CDC relay such as Debezium's outbox event router maps committed outbox rows
into broker records. CDC removes the application-level dual write; it does
not remove duplicate delivery, ordering constraints, or consumer retries.
Partition by aggregate when order matters; check aggregate versions, detect
gaps and reconcile before applying later versions to a projection.

The example above uses one SQLite database to model separate transaction
boundaries, not a broker or distributed database. Dedup and projection writes
commit atomically, but external effects (email, payments) need a separate
idempotency or reconciliation contract. Test crash-before-commit, duplicate
delivery after commit, reordering, incompatible schemas and stalled consumers.
Retain dedup keys for the entire possible redelivery/replay interval. Monitor
oldest unpublished age, consumer lag and dead-letter growth.

## Trade-offs
| Choice | Gains | Costs |
|---|---|---|
| Async events | Decoupling, resilience, buffering | Eventual consistency, harder debugging |
| Fat events | Consumers independent of producer | Larger payloads, schema coupling, stale copies |
| Thin events | Small, always-fresh data on callback | Callback load and runtime coupling |
| Choreography | No single point, easy to add steps | Business flow is implicit and scattered |
| Orchestration | Flow visible in one place | Coordinator becomes a coupling hot spot |
| Outbox + relay | No lost events | Extra table, relay operation, slight latency |

## Gotchas
- **Dual write:** saving to the DB and publishing to the broker as two steps will eventually lose or invent events. Use the outbox or CDC.
- **Duplicates and reordering** are normal. Idempotent consumers and version/sequence checks are mandatory.
- **Poison messages** block a partition; use retry with backoff and a dead-letter queue.
- **Hidden coupling:** consumers depending on exact payload fields turns events into a distributed API with no versioning discipline.
- **Event storms and cycles:** service A reacts to B which reacts to A. Draw the event flow.
- **Tracing:** propagate correlation IDs in headers ([[observability-logs-metrics-traces]]).
- **Read-your-writes:** a user may not see their change right after the write; design UI around it (optimistic UI, return the new state in the response).
- Treating the broker as a database: retention, compaction and replay limits differ from a store of record.

## Related
- [[message-queues-and-streams]] - the broker technologies underneath.
- [[cqrs-and-event-sourcing]] - events as state and read-model projection.
- [[distributed-transactions-and-sagas]] - coordinating multi-service workflows.
- [[idempotency-and-exactly-once]] - making at-least-once safe.
- [[choosing-communication-style]] - sync vs async decision guide.
- [[webhooks]] - events pushed to external parties over HTTP.
- [[change-data-capture]] - row-level change streams from the database, and when to prefer domain events.
- [[schema-evolution-and-serialization]] - evolving event schemas without breaking consumers.
- [[asyncapi-and-event-contracts]] - writing the contract of each event down
- [[durable-execution-and-workflow-engines]] - coordinating agent actions across failures.

## References
- Debezium, Outbox Event Router (CDC configuration): https://debezium.io/documentation/reference/stable/transformations/outbox-event-router.html
- Martin Fowler, "What do you mean by Event-Driven?" (martinfowler.com).
- Chris Richardson, "Transactional outbox" (microservices.io).
- Gregor Hohpe and Bobby Woolf, *Enterprise Integration Patterns*.
- Martin Kleppmann, *Designing Data-Intensive Applications* (1st ed.), ch. 11.
- Adam Bellemare, *Building Event-Driven Microservices*.
