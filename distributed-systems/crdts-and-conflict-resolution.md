---
title: CRDTs and conflict resolution
category: distributed-systems
tags: [crdt, conflict-resolution, last-writer-wins, g-counter, or-set, version-vector, eventual-consistency, local-first, automerge, yjs, multi-leader]
use_cases:
  - "merge edits made on two offline devices without losing either one"
  - "accept writes in several regions at once and converge"
  - "choose between last-writer-wins, app-level merge, operational transformation and a CRDT"
  - "keep a counter or a set correct when replicas update it concurrently"
status: stable
last_verified: 2026-12-24
sources:
  - https://arxiv.org/abs/1805.06358
  - "Shapiro, Preguica, Baquero, Zawirski, Conflict-free Replicated Data Types, SSS 2011"
  - https://www.inkandswitch.com/essay/local-first/
  - https://automerge.org/docs/hello/
  - https://docs.yjs.dev/
  - "Designing Data-Intensive Applications, Martin Kleppmann (1st ed., ch. 5, multi-leader and leaderless replication)"
---

# CRDTs and conflict resolution

## Summary
When more than one replica accepts writes (offline devices, several regions, leaderless stores), two of them can change the same data without knowing about each other. You must either prevent that, or decide how the versions merge. A conflict-free replicated data type (CRDT) is a data structure whose merge is defined so that replicas which have seen the same updates hold the same value, in whatever order the updates arrived and without coordination.

## Key concepts
- **Concurrent:** neither write knew about the other. Wall-clock order does not tell you this; version vectors do ([[time-clocks-and-ordering]]).
- **Strong eventual consistency:** replicas that received the same set of updates are in the same state.
- **State-based CRDT:** replicas exchange state and merge it. Merge must be commutative, associative and idempotent, and updates may only move the state forward, so duplicated and reordered messages are harmless.
- **Operation-based CRDT:** replicas exchange operations. Smaller messages, but delivery must be exactly-once and causally ordered.
- **G-Counter / PN-Counter:** one slot per replica; the value is the sum. PN adds a second set of slots for decrements.
- **LWW-Register:** keep the write with the highest timestamp and discard the other.
- **OR-Set (observed-remove):** each add has a unique tag and a remove deletes only the tags it has seen, so a concurrent add survives.
- **Sequence CRDT:** gives each character or list item a stable identity, for text and ordered lists. Use a library.
- **Tombstone:** a record that something was deleted, so that an old copy does not bring it back.

## When to use / scenarios
- Offline-first and local-first apps, collaborative editing, multi-region active-active data that tolerates merging (carts, likes, presence, preferences).
- Ladder of options, simplest first:
  1. **Avoid conflicts:** give each record one home (one region, one device, one leader).
  2. **Detect them:** a version check or `If-Match`, and let the user or caller retry.
  3. **Last-writer-wins:** only where losing a concurrent write is acceptable.
  4. **Domain merge:** field by field, or by a business rule.
  5. **CRDT:** when both edits must survive automatically.
- When NOT: invariants across replicas, such as "stock never below zero" or "unique username". Both sides can be locally valid and the merged result invalid. These need coordination ([[consensus-raft-paxos]], [[transactions-and-isolation-levels]]).

## How it works / example

```python
import random
import uuid

class PNCounter:
    def __init__(self, replica):
        self.replica, self.up, self.down = replica, {}, {}
    def add(self, n):
        side = self.up if n >= 0 else self.down
        side[self.replica] = side.get(self.replica, 0) + abs(n)   # only ever write your own slot
    def merge(self, other):
        for mine, theirs in ((self.up, other.up), (self.down, other.down)):
            for r, n in theirs.items():
                mine[r] = max(mine.get(r, 0), n)                  # max: idempotent, any order
    def value(self):
        return sum(self.up.values()) - sum(self.down.values())

class ORSet:
    def __init__(self):
        self.adds, self.removed = {}, set()                       # item -> tags; tombstoned tags
    def add(self, item):
        self.adds.setdefault(item, set()).add(uuid.uuid4().hex)
    def remove(self, item):
        self.removed |= self.adds.get(item, set())                # only the tags seen here
    def merge(self, other):
        for item, tags in other.adds.items():
            self.adds.setdefault(item, set()).update(tags)
        self.removed |= other.removed
    def value(self):
        return {i for i, tags in self.adds.items() if tags - self.removed}

# Two replicas count while partitioned, then sync in a random order with duplicates.
a, b = PNCounter("a"), PNCounter("b")
a.add(5); b.add(3); b.add(-1)
syncs = [(a, b), (b, a)] * 3
random.shuffle(syncs)
for dst, src in syncs:
    dst.merge(src)
assert a.value() == b.value() == 7

# The phone removes milk while the laptop, offline, adds it again.
phone, laptop = ORSet(), ORSet()
phone.add("milk"); laptop.merge(phone)
phone.remove("milk")
laptop.add("milk")
phone.merge(laptop); laptop.merge(phone)
assert phone.value() == laptop.value() == {"milk"}                # add wins over a concurrent remove
print("converged")
```

With last-writer-wins on the whole list, one of the two edits would have vanished without an error.

## Trade-offs
- **LWW vs CRDT:** LWW is one timestamp and loses data silently; a CRDT keeps both edits and costs metadata and complexity.
- **State vs operations:** sending state is robust and large; deltas or operations are small but need a reliable, causal channel.
- **CRDT vs operational transformation for text:** OT normally relies on a central server to order operations; CRDTs merge peer to peer but carry per-character metadata. With a server in the middle anyway, either works ([[design-collaborative-editor]]).
- **Automatic merge vs asking the user:** automatic is smooth, but can produce a result nobody intended. For prices or contract text, show the conflict.
- **Library vs own:** counters, sets and registers are reasonable to write yourself. For text, lists and nested documents use Automerge or Yjs.

## Gotchas
- Convergence is not correctness: all replicas agree on a merged value that may still break a business rule.
- LWW with device clocks: a phone whose clock is an hour fast wins every conflict. Use server-assigned versions. Hybrid logical clocks keep causal order (a write made after seeing another one wins), but between concurrent writes the fast clock still wins, so also reject timestamps too far ahead.
- Merging a counter as a plain number with `max` loses increments; summing whole values double counts on every sync.
- Reusing a replica id, for example after restoring a backup or cloning a device, corrupts per-replica counters.
- Tombstones grow forever unless you know that every replica has seen them; a device returning after garbage collection can resurrect deleted items.
- Moving an item as delete plus insert duplicates it when two users move it at once.
- Merged state still needs authorization and validation: a malicious client can send any operation.

## Related
- [[replication]] - multi-leader and leaderless setups that create conflicts.
- [[consistency-models]] - where strong eventual consistency sits.
- [[time-clocks-and-ordering]] - version vectors and hybrid logical clocks.
- [[offline-first-and-service-workers]] - the sync queue around the merge.
- [[design-collaborative-editor]] - a full system using these ideas.
- [[merkle-trees-and-anti-entropy]] - finding which data differs before merging.

## References
- Shapiro, Preguica, Baquero, Zawirski, "Conflict-free Replicated Data Types" (INRIA RR-7687 and SSS 2011).
- Preguica, Baquero, Shapiro, "Conflict-free Replicated Data Types (CRDTs)" (2018 overview): https://arxiv.org/abs/1805.06358
- Kleppmann et al., "Local-first software" (Ink & Switch, 2019).
- Kleppmann, *Designing Data-Intensive Applications* (1st ed., 2017), ch. 5.
- Automerge and Yjs documentation.
