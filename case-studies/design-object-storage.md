---
title: Design an object storage service (S3-like)
category: case-studies
tags: [object-storage, s3, erasure-coding, durability, metadata, placement, blob, repair, case-study]
use_cases:
  - "practice the S3 object storage system design interview question"
  - "decide between three replicas and erasure coding for a storage cluster"
  - "store billions of small files without exhausting inodes and disk seeks"
  - "keep data durable while disks fail every day"
status: draft
last_verified: 2026-12-25
sources:
  - https://www.usenix.org/conference/atc12/technical-sessions/presentation/huang
  - https://www.microsoft.com/en-us/research/publication/erasure-coding-in-windows-azure-storage/
  - https://aws.amazon.com/s3/consistency/
  - https://web.stanford.edu/class/cs240/old/sp2014/readings/haystack.pdf
  - "System Design Interview, Vol. 2 (Alex Xu, Sahn Lam), 2022, ch. 9 'S3-like Object Storage'"
---

# Design an object storage service (S3-like)

## Summary
Object storage keeps immutable blobs under a bucket and a key, over HTTP, at very large scale and low cost. The central decision is to separate metadata (names, versions, locations; small and transactional) from data (bytes; large and immutable). Data nodes append objects to big files and spread copies or erasure-coded fragments over failure domains. Background jobs find damage and repair it faster than disks fail. An object exists from the moment its metadata record commits. To *use* such a service, read [[blob-object-storage]]; this topic is about building one.

## Key concepts
- **Object:** bytes plus metadata, written once and replaced as a whole. There are no partial updates.
- **Metadata service:** maps `(bucket, key, version)` to size, checksum and block locations; supports listing by prefix.
- **Data service:** stores blocks by ID and knows nothing about names.
- **Placement:** choosing nodes in different racks or zones, so that one failure cannot take out too many fragments.
- **Erasure coding (k + m):** split data into k fragments and compute m parity fragments; any k of them restore the data. Storage cost is (k + m) / k, compared with 3 for three replicas.
- **Local reconstruction codes (LRC):** extra parity for smaller groups, so the common single failure is repaired by reading fewer fragments. Azure Storage described them, reaching an overhead of 1.33 times.
- **Durability and availability:** the chance that data still exists, and the chance that you can read it now. They need different measures.
- **Garbage collection and compaction:** reclaiming space from deleted objects and abandoned uploads.
- **Scrubbing:** reading stored data regularly to verify checksums.

## When to use / scenarios
Use the design for backups, media, data lakes and any store of large immutable files. The packing of small files into large ones also helps in an ordinary image service.
**When NOT to:** almost nobody should build this for production, because a managed service or an existing open-source system already has years of failure handling in it. It suits neither frequent small in-place updates (use block storage or a database) nor low-latency key-value reads ([[design-key-value-store]]).

## How it works / example

### 1. Requirements
**Functional:** create buckets; put, get and delete objects; range reads; multipart upload; listing by prefix; versioning; lifecycle rules.
**Non-functional:** very high durability; read-after-write consistency, which S3 also provides; growth by adding machines; low cost per byte; tenant isolation.

### 2. Estimation (assumptions)
- 100 PB of user data with an average object of 1 MB: 100 billion objects.
- Metadata of 1 KB each: 100 TB, so it must be sharded.
- Raw capacity: 300 PB with three replicas, 150 PB with an 8 + 4 code. The difference pays for a lot of engineering.
- With 20 TB disks at 80% full, 150 PB needs about 9,400 disks. At an assumed 2% yearly failure rate, a disk dies roughly every two days. Repair is normal operation.

### 3. API
```
PUT    /{bucket}/{key}            -> ETag, version
GET    /{bucket}/{key}            Range: bytes=0-1048575
DELETE /{bucket}/{key}            -> delete marker when versioned
GET    /{bucket}?prefix=a/&delimiter=/&continuation-token=...
POST   /{bucket}/{key}?uploads    then PUT parts, then complete
```
Large transfers go through presigned URLs, so application servers never carry the bytes.

### 4. Data model
```
bucket  (name PK, owner, policy, versioning)
object  (bucket, key, version) -> size, checksum, created_at, layout, [block ids], state
block   block_id -> [(node, volume file, offset, length)] x fragments
```
Shard objects by a hash of `(bucket, key)` for even load, which makes listing hard, or by key range, which makes listing natural and needs splitting of hot ranges. Real systems usually choose ranges.

### 5. Architecture
```
 client -> load balancer -> API nodes -> auth/policy
                              |  1 place + write fragments            2 commit metadata
                              v                                          v
              data nodes (rack A | rack B | rack C)          metadata store (sharded, consensus)
                              ^                                          ^
             placement service (heartbeats, free space)     GC, lifecycle, scrub, repair workers
```
**Write path:** stream the body, compute the checksum, write fragments to different racks, wait until enough are durable, commit the metadata, then answer. A crash before the commit leaves orphan fragments for the garbage collector and never a visible half object.
**Read path:** look up metadata, read any k fragments (ask for one or two more and use the fastest), verify the checksum, stream.

**Small objects:** one file per object wastes inodes and needs several disk operations per read. Facebook's Haystack paper describes the alternative: append many objects to large volume files and keep a compact index of offsets in memory, so a read costs about one disk seek.

### 6. Erasure coding in a few lines
Fragments are points of a polynomial over a finite field. Any k points define it:

```python
import hashlib, os
from itertools import combinations

EXP, LOG = [0] * 512, [0] * 256                    # arithmetic in GF(256)
x = 1
for i in range(255):
    EXP[i], LOG[x] = x, i
    x = (x << 1) ^ (0x11D if x & 0x80 else 0)
for i in range(255, 512):
    EXP[i] = EXP[i - 255]

def mul(a, b):
    return 0 if a == 0 or b == 0 else EXP[LOG[a] + LOG[b]]

def div(a, b):
    return 0 if a == 0 else EXP[LOG[a] - LOG[b] + 255]

def interpolate(points, at):
    """Coefficients that combine the fragments at `points` into the fragment `at`."""
    out = []
    for i in points:
        c = 1
        for j in points:
            if i != j:
                c = mul(c, div(at ^ j, i ^ j))     # subtraction is XOR in this field
        out.append(c)
    return out

def combine(fragments, at):
    points = sorted(fragments)
    coeffs = interpolate(points, at)
    size = len(fragments[points[0]])
    result = bytearray(size)
    for c, p in zip(coeffs, points):
        for n, byte in enumerate(fragments[p]):
            result[n] ^= mul(c, byte)
    return bytes(result)

def encode(data, k, m):
    size = -(-len(data) // k)
    padded = data.ljust(size * k, b"\0")
    frags = {i: padded[i * size:(i + 1) * size] for i in range(k)}     # plain data first
    frags.update({k + j: combine({i: frags[i] for i in range(k)}, k + j) for j in range(m)})
    return frags

def decode(available, k, length):
    chosen = dict(sorted(available.items())[:k])
    if len(chosen) < k:
        raise IOError("too many fragments lost")
    data = b"".join(chosen[i] if i in chosen else combine(chosen, i) for i in range(k))
    return data[:length]

blob = os.urandom(300) + b"end"
frags = encode(blob, k=4, m=2)
want = hashlib.sha256(blob).digest()
for lost in combinations(range(6), 2):             # any two of six may disappear
    left = {i: f for i, f in frags.items() if i not in lost}
    assert hashlib.sha256(decode(left, 4, len(blob))).digest() == want
assert combine({i: frags[i] for i in (0, 2, 3, 5)}, 4) == frags[4]      # rebuild one fragment
try:
    decode({i: frags[i] for i in (0, 1, 2)}, 4, len(blob))
except IOError as e:
    print("three lost:", e)

def rack_safe(placement, m):
    """Losing any one rack must cost at most m fragments."""
    return max(placement.count(r) for r in placement) <= m

assert rack_safe(["A", "A", "B", "B", "C", "C"], m=2)
assert not rack_safe(["A", "A", "A", "B", "B", "C"], m=2)
print("overhead 4+2:", len(frags) / 4)
```

Production systems use tested libraries with vector instructions, never code like this.

### 7. Keeping data safe
- **Repair:** when a node goes silent, wait for a short time (it may be a reboot), then rebuild its fragments on many other nodes in parallel. Give priority to objects with the fewest remaining fragments, and cap the bandwidth.
- **Scrub:** verify checksums regularly; disks return wrong bytes without an error.
- **Delete safely:** mark, wait for a grace period, then collect. The collector must compare against metadata that is newer than the fragments it inspects, or it removes uploads in progress.
- **Correlated failures:** the same firmware, the same deploy and the same operator command hit all copies. Roll out by zone and keep versions or write-once locks against mistakes and ransomware.

## Trade-offs
- **Replication or erasure coding:** copies read fast, repair cheaply and suit small or hot objects; coding halves the space or better and costs CPU, more connections per read and heavy repair traffic. Many systems write replicas first and encode later.
- **Wide or narrow codes:** 16 + 4 is cheaper than 4 + 2 and touches more machines for each read and repair.
- **Listing:** strongly consistent, ordered listing is convenient and limits how metadata can be sharded.
- **Deduplication:** saves space for repeated content, and adds reference counting and a side channel between tenants.

## Gotchas
- Calculating durability from independent disk failures and publishing many nines. Correlated failures and software bugs dominate.
- Sequential key names (dates) concentrate traffic on one metadata range.
- Abandoned multipart uploads take space invisibly. Expire them.
- A full cluster cannot repair itself. Stop well before 100%.
- Trusting a checksum computed after the network hop. Check the client's one end to end.
- Overwriting data in place. New version, then switch the metadata.
- Public buckets by accident: deny public access by default.

## Related
- [[blob-object-storage]] - using object storage in an application
- [[replication]] - copies, quorums and failover
- [[partitioning-and-sharding]] - splitting the metadata
- [[design-file-sync]] - a product built on top of it
- [[lakehouse-and-table-formats]] - tables on object storage

## References
- Huang et al., Erasure Coding in Windows Azure Storage (USENIX ATC 2012): https://www.usenix.org/conference/atc12/technical-sessions/presentation/huang
- AWS, S3 consistency: https://aws.amazon.com/s3/consistency/
- Beaver et al., Finding a needle in Haystack: https://web.stanford.edu/class/cs240/old/sp2014/readings/haystack.pdf
- Alex Xu and Sahn Lam, *System Design Interview, Vol. 2* (2022)
