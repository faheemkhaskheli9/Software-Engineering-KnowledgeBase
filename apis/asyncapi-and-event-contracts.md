---
title: AsyncAPI, CloudEvents and event contracts
category: apis
tags: [asyncapi, cloudevents, event-contract, messaging, schema-registry, kafka, documentation, compatibility]
use_cases:
  - "document which topics and events our services publish, the way OpenAPI documents REST"
  - "a producer renamed a field in an event and three consumers broke"
  - "choose a standard envelope for events that cross teams or clouds"
  - "check in CI that a changed event stays compatible with existing consumers"
status: draft
last_verified: 2026-12-25
applies_to: ["asyncapi >=3.0.0"]
sources:
  - https://www.asyncapi.com/docs/reference/specification/v3.1.0
  - https://asyncapi.com/blog/release-notes-3.0.0
  - https://www.asyncapi.com/docs/migration/migrating-to-v3
  - https://github.com/cloudevents/spec/blob/main/cloudevents/spec.md
  - https://docs.confluent.io/platform/current/schema-registry/fundamentals/schema-evolution.md
---

# AsyncAPI, CloudEvents and event contracts

## Summary
An event is a public API whose callers the producer cannot see. It therefore needs what a REST API has: a written contract, compatibility rules and an owner. AsyncAPI describes channels, operations and messages in a machine-readable file. CloudEvents standardises the envelope around the payload. A schema registry enforces compatible payload changes at publish time. They solve different parts of the problem and work well together.

## Key concepts
- **AsyncAPI document:** YAML or JSON with `servers`, `channels` (topics, queues, WebSocket paths), `operations`, and `components` for reusable messages and schemas. Version 3 separated operations from channels, so one channel can be described once and reused.
- **`action: send` or `receive`:** stated from the point of view of the application the document describes. Version 2's `publish` and `subscribe` were often read the wrong way round.
- **Bindings:** protocol details, such as Kafka keys and partitions or AMQP exchanges, kept apart from the general description.
- **CloudEvents envelope:** required attributes are `id`, `source`, `specversion` and `type`. The pair `source` + `id` must be unique for each distinct event, which gives consumers a deduplication key.
- **Schema registry:** stores versions of payload schemas and rejects incompatible ones. Confluent's default mode is BACKWARD: a consumer with the new schema can read data written with the previous one. The transitive variants check against all earlier versions.
- **Event type is the contract's name:** `com.example.order.placed.v1` tells consumers what to expect; a topic name alone does not.
- **Fact or command:** "order placed" describes something that happened, with any number of listeners. "Send invoice" expects one handler.

## When to use / scenarios
- **Events cross a team boundary:** write an AsyncAPI file next to the producer's code, publish it in the catalogue and check it in CI.
- **Events cross vendors or protocols:** use CloudEvents, so routing, tracing and deduplication work without opening the payload.
- **High-volume streams with many consumers:** add a schema registry with Avro, Protobuf or JSON Schema ([[schema-evolution-and-serialization]]).
- **Partner callbacks over HTTP:** describe [[webhooks]] the same way, plus signing and retry rules.
- **When NOT to:** for in-process events inside one codebase, where types are the contract, or for a single queue between two workers owned by one team. A specification that nobody generates from or checks will be out of date within months.

## How it works / example
A minimal version 3 document for a service that sends one event:

```yaml
asyncapi: 3.0.0
info: { title: Order service, version: 1.4.0 }
channels:
  orderEvents:
    address: orders.events
    messages:
      orderPlaced: { $ref: '#/components/messages/OrderPlaced' }
operations:
  publishOrderPlaced:
    action: send
    channel: { $ref: '#/channels/orderEvents' }
    messages: [ { $ref: '#/channels/orderEvents/messages/orderPlaced' } ]
components:
  messages:
    OrderPlaced:
      name: com.example.order.placed.v1
      contentType: application/cloudevents+json
      payload:
        type: object
        required: [order_id, total_cents, currency]
        properties:
          order_id: { type: string }
          total_cents: { type: integer }
          currency: { type: string }
```

```
change schema -> CI: compare with released versions -> compatible?  -> publish + docs
                                                      -> breaking?   -> new type ...v2,
                                                         send both until v1 has no readers
```

The two run-time duties, checking a schema change and deduplicating by envelope, in plain Python:

```python
import uuid

def breaking_for_readers(old, new):
    """Can consumers written for `old` still read events produced with `new`?"""
    problems = []
    for field in old["required"]:
        if field not in new["properties"]:
            problems.append(f"required field {field} removed")
        elif field not in new["required"]:
            problems.append(f"{field} is no longer guaranteed")
    for field, kind in old["properties"].items():
        if field in new["properties"] and new["properties"][field] != kind:
            problems.append(f"{field} changed {kind} -> {new['properties'][field]}")
    return problems

v1 = {"required": ["order_id", "total_cents"],
      "properties": {"order_id": "string", "total_cents": "integer"}}
added = {"required": ["order_id", "total_cents"],
         "properties": {**v1["properties"], "coupon": "string"}}
renamed = {"required": ["order_id", "amount"],
           "properties": {"order_id": "string", "amount": "integer"}}
assert breaking_for_readers(v1, added) == []
assert breaking_for_readers(v1, renamed) == ["required field total_cents removed"]

def event(type_, source, data, id_=None):
    return {"specversion": "1.0", "id": id_ or str(uuid.uuid4()),
            "source": source, "type": type_, "data": data}

class Consumer:
    handled_types = {"com.example.order.placed.v1"}
    def __init__(self):
        self.seen, self.revenue, self.ignored = set(), 0, 0
    def on(self, e):
        missing = {"id", "source", "specversion", "type"} - e.keys()
        if missing:
            raise ValueError(f"not a CloudEvent, missing {sorted(missing)}")
        if e["type"] not in self.handled_types:
            self.ignored += 1                      # unknown types are normal, not errors
            return
        key = (e["source"], e["id"])
        if key in self.seen:
            return
        self.seen.add(key)                         # in production: same transaction as the effect
        self.revenue += e["data"]["total_cents"]   # unknown extra fields are ignored

c = Consumer()
e = event("com.example.order.placed.v1", "/orders", {"order_id": "o1", "total_cents": 500, "x": 1})
for message in (e, e, event("com.example.order.shipped.v1", "/orders", {})):
    c.on(message)
assert (c.revenue, c.ignored) == (500, 1)
print("revenue", c.revenue)
```

Look at the direction of the check. Here old readers meet new events, which registries call FORWARD compatibility. BACKWARD protects new readers that replay old events. A long-lived topic with replay usually needs both (FULL).

## Trade-offs
- **Specification first or code first:** writing the file first starts discussion before code exists; generating it from code keeps it accurate. In both cases CI must fail when they differ.
- **Fat or thin events:** full state saves consumers a call back and couples them to more fields; an ID with a link stays small and adds load and race conditions ([[event-driven-architecture]]).
- **Registry enforcement:** stops bad events at the source, and becomes one more dependency for producers. Cache schemas in the client.
- **CloudEvents binary or structured mode:** binary mode puts attributes in headers and leaves the payload alone; structured mode keeps everything in one JSON body that is easier to store and forward.

## Gotchas
- Adding a value to an enum breaks consumers that switch over it without a default branch.
- Units and meaning can change while the schema stays identical: net to gross, seconds to milliseconds. Use a new field name.
- Reusing the same `id` for a corrected event makes consumers drop the correction.
- Putting the partition key only in the payload. Document the key, because ordering depends on it ([[message-queues-and-streams]]).
- Personal data in events lives on in every consumer's store and in the retained log.
- Publishing internal row changes as public events couples consumers to your tables.
- Mixing AsyncAPI 2 and 3 tools: the documents are structured differently, so migrate with the official converter and guide.

## Related
- [[schema-evolution-and-serialization]] - Avro, Protobuf and compatibility modes in depth
- [[event-driven-architecture]] - when to use events at all
- [[webhooks]] - event contracts over plain HTTP
- [[api-versioning-and-evolution]] - the same discipline for request-response APIs
- [[integration-and-contract-testing]] - testing consumers against the contract

## References
- AsyncAPI 3.1.0 specification: https://www.asyncapi.com/docs/reference/specification/v3.1.0
- Migrating to version 3: https://www.asyncapi.com/docs/migration/migrating-to-v3
- CloudEvents specification: https://github.com/cloudevents/spec/blob/main/cloudevents/spec.md
- Confluent, Schema evolution and compatibility: https://docs.confluent.io/platform/current/schema-registry/fundamentals/schema-evolution.md
