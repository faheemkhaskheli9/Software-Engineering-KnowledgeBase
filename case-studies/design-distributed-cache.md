---
title: Design a distributed cache
category: case-studies
tags: [distributed-cache, redis, memcached, hash-slots, eviction, lru, hot-key, thundering-herd, leases, case-study]
use_cases:
  - "practice the distributed cache system design interview question"
  - "design a Redis or Memcached style cluster with sharding and failover"
  - "the database is overwhelmed when a popular cache key expires"
  - "one hot key overloads a single cache node"
  - "add cache nodes without losing most of the hit rate"
status: draft
last_verified: 2026-12-25
sources:
  - https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/
  - https://www.usenix.org/conference/nsdi13/technical-sessions/presentation/nishtala
  - https://pdos.csail.mit.edu/6.824/papers/memcache-faq.txt
---

# Design a distributed cache

## Summary
A distributed cache keeps recently used results in the memory of many machines, so that reads are fast and the database sees only misses. The design has four parts: a fast single node with a memory limit and an eviction rule, a way to map keys to nodes that survives resizing, replication for availability, and protection for the database behind it when keys expire or nodes fail. The cache may lose data at any time; the system around it must stay correct and stay up when that happens. This topic builds the cache itself. For when and how to use one, read [[caching-strategies]].

## Key concepts
- **Hash slots:** Redis Cluster maps each key to one of 16,384 slots (CRC16 of the key, modulo 16,384), and slots to nodes. Moving a slot moves only its keys. **Consistent hashing** is the client-side alternative ([[consistent-hashing]]).
- **Hash tag:** only the text within `{...}` is hashed, so `{user:7}:cart` and `{user:7}:profile` share a slot and can be used in one multi-key command.
- **Smart client:** caches the slot map and talks directly to the right node. After a `MOVED` reply it updates the map; `ASK` redirects a single request during a migration.
- **Eviction:** what to drop when memory is full: LRU, LFU or an approximation that samples a few keys. **Expiry (TTL)** is separate: it limits staleness.
- **Thundering herd (stampede):** many clients miss the same key together and all ask the database.
- **Lease:** a token given to one client on a miss. Only that client may fill the key, and a delete cancels it. Facebook used leases to prevent both stampedes and stale writes.
- **Hot key:** one key with more traffic than one node can serve. Sharding cannot split it.

## When to use / scenarios
Use it for read-heavy data that is expensive to compute and may be slightly old: sessions, profiles, rendered fragments, permissions with a short lifetime, rate-limit counters.
**When NOT to:** if one server's memory holds the working set, use an in-process cache, and if the database already answers in time, use none. A cache is not a system of record. In real projects run Redis, Valkey or Memcached, or a managed service, instead of writing one.

## How it works / example

### 1. Requirements
**Functional:** `get`, `set` with TTL, `delete`, atomic increment and compare-and-set; optional multi-get.
**Non-functional:** latency below a millisecond inside a data centre; scale out by adding nodes; a node failure must cost a part of the hit rate and not the service; bounded memory. Weak consistency is accepted and documented.

### 2. Estimation (assumptions)
- 1 billion hot objects of 500 bytes plus 100 bytes of overhead: 600 GB.
- With 50 GB usable per node: 12 primaries, and 24 nodes with one replica each.
- 2 million reads per second over 12 primaries: about 167,000 per node.
- **Failure arithmetic:** at a 98% hit rate the database serves 40,000 reads per second. Losing one of 12 primaries without a replica adds up to 163,000. Plan for that number, not for the normal one.

### 3. Architecture
```
 app -> small local cache -> smart client -- slot map --> primary A (slots 0-5460)    -> replica A'
                                       \----------------> primary B (5461-10922)      -> replica B'
                                        \---------------> primary C (10923-16383)     -> replica C'
 nodes gossip health and slot ownership; a majority of primaries agrees to fail one over
 miss -> lease -> one loader -> database -> set
```

### 4. Node internals
A hash table gives O(1) access, and an ordered list or sampled access times decide eviction. Running commands on one thread makes each atomic without locks; network and disk work can use others. Allocate memory in size classes to limit fragmentation. Delete expired keys when they are read and also in the background, or keys nobody reads will hold memory for ever.

### 5. Leases, stale writes and hot keys

```python
import itertools
from collections import OrderedDict

def crc16(data):                                  # CRC16-XMODEM, as Redis Cluster uses
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xFFFF
    return crc

def slot(key):
    start = key.find("{")
    if start != -1:
        end = key.find("}", start + 1)
        if end > start + 1:                       # an empty tag is ignored
            key = key[start + 1:end]
    return crc16(key.encode()) % 16384

assert crc16(b"123456789") == 0x31C3
assert slot("{user:7}:cart") == slot("{user:7}:profile") == slot("user:7")

class Node:
    def __init__(self, capacity, lease_seconds=10):
        self.capacity, self.lease_seconds = capacity, lease_seconds
        self.data = OrderedDict()                 # key -> (value, expires_at), oldest first
        self.leases, self.tokens = {}, itertools.count(1)

    def get(self, key, now):
        """('hit', value) | ('lease', token) for one caller | ('wait', None) for the rest."""
        entry = self.data.get(key)
        if entry and entry[1] > now:
            self.data.move_to_end(key)
            return "hit", entry[0]
        self.data.pop(key, None)
        lease = self.leases.get(key)
        if lease and lease[1] > now:
            return "wait", None
        token = next(self.tokens)
        self.leases[key] = (token, now + self.lease_seconds)
        return "lease", token

    def set(self, key, value, token, now, ttl):
        lease = self.leases.get(key)
        if not lease or lease[0] != token:
            return False                          # deleted or re-leased meanwhile
        del self.leases[key]
        self.data[key] = (value, now + ttl)
        self.data.move_to_end(key)
        while len(self.data) > self.capacity:
            self.data.popitem(last=False)
        return True

    def delete(self, key):
        self.data.pop(key, None)
        self.leases.pop(key, None)                # a fill already under way becomes invalid

n = Node(capacity=2)
answers = [n.get("price:1", now=0)[0] for _ in range(1000)]
assert answers.count("lease") == 1                # 1000 misses, one database query

_, token = n.get("price:2", now=0)
value_read_from_db = 10
n.delete("price:2")                               # another request changed the price
assert n.set("price:2", value_read_from_db, token, now=1, ttl=60) is False    # stale fill refused

for i, key in enumerate("abc"):
    _, token = n.get(key, now=i)
    assert n.set(key, key.upper(), token, now=i, ttl=60)
assert list(n.data) == ["b", "c"]                 # least recently used "a" was evicted

owner = {s: s * 3 // 16384 for s in range(16384)}           # three nodes
moved = {s: (3 if s % 4 == 0 else o) for s, o in owner.items()}   # fourth takes a quarter
keys = [f"k{i}" for i in range(20000)]
by_slots = sum(owner[slot(k)] != moved[slot(k)] for k in keys) / len(keys)
by_modulo = sum(crc16(k.encode()) % 3 != crc16(k.encode()) % 4 for k in keys) / len(keys)
print(f"keys moved when adding a node: slots {by_slots:.0%}, hash modulo n {by_modulo:.0%}")
assert by_slots < 0.3 < 0.7 < by_modulo
```

Callers who get "wait" sleep briefly and try again, or use the old value if the application allows it.

**Hot keys:** find them by sampling on client or node. Then keep a copy in each application process for a second or two, or store several copies (`key#1` to `key#8`) and read a random one.

### 6. Failure handling
- **Node lost:** promote its replica. Replication is asynchronous, so the newest writes may disappear.
- **Network split:** in Redis Cluster the side without a majority of primaries stops serving after a timeout, which limits lost writes and reduces availability.
- **Empty cache after a restart:** fill it before full traffic, or let requests through gradually. Limit concurrent database loads whatever happens ([[backpressure-and-load-shedding]]).
- **Whole cache down:** short timeouts, a circuit breaker ([[resilience-patterns]]) and a reduced service. Test this case.

## Trade-offs
- **Smart client, proxy or server-side redirect:** a smart client saves a hop and must be right in every language; a proxy is simple for applications and costs latency and operation.
- **Replicas or more shards:** replicas survive failures and spread hot reads; shards add memory. Reading from replicas returns older data.
- **LRU or LFU:** LRU adapts quickly, and one scan can flush it; LFU keeps steady favourites and reacts slowly to change.
- **Persistence:** a snapshot avoids a cold start and uses disk and memory. It does not turn the cache into a database.

## Gotchas
- Giving thousands of keys the same TTL at the same moment makes them expire together. Add random variation.
- Cached "not found" results prevent repeated misses; keep them short, and delete them when the object is created.
- Large values block a single-threaded node and saturate its network. Split or compress them.
- `KEYS *` and other long commands stop every client. Use incremental scans.
- Multi-key commands fail across slots; a hash tag that is too broad puts everything on one node.
- Deploying a new value format while old entries exist. Put a version in the key.
- An average hit rate hides one bad key family. Measure per prefix.
- An open cache port gives the internet your sessions. Require authentication, TLS and a private network.

## Related
- [[caching-strategies]] - cache-aside, write-through and invalidation
- [[consistent-hashing]] - the other way to place keys
- [[design-key-value-store]] - the durable relative of this system
- [[choosing-a-caching-strategy]] - picking an approach for a given problem
- [[replication]] - failover and lag

## References
- Redis Cluster specification: https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/
- Nishtala et al., Scaling Memcache at Facebook (NSDI 2013): https://www.usenix.org/conference/nsdi13/technical-sessions/presentation/nishtala
- MIT 6.824, Memcache FAQ: https://pdos.csail.mit.edu/6.824/papers/memcache-faq.txt
