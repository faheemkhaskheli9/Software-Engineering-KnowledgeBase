---
title: Data lakehouse and open table formats (Iceberg, Delta Lake, Hudi)
category: data
tags: [lakehouse, data-lake, apache-iceberg, delta-lake, apache-hudi, parquet, table-format, time-travel, compaction, catalog, object-storage]
use_cases:
  - "store analytics tables as Parquet on S3 and query them from several engines"
  - "add ACID updates, deletes and schema changes to a data lake"
  - "choose between a cloud data warehouse and an Iceberg or Delta lakehouse"
  - "queries on a data lake got slow because of millions of small files"
status: stable
last_verified: 2026-12-24
sources:
  - https://iceberg.apache.org/spec/
  - https://github.com/delta-io/delta/blob/master/PROTOCOL.md
  - https://hudi.apache.org/docs/overview
  - https://www.vldb.org/pvldb/vol13/p3411-armbrust.pdf
  - https://www.cidrdb.org/cidr2021/papers/cidr2021_paper17.pdf
  - https://opensource.googleblog.com/2025/08/whats-new-in-iceberg-v3.html
  - https://docs.aws.amazon.com/AmazonS3/latest/userguide/working-with-apache-iceberg-v3.html
---

# Data lakehouse and open table formats (Iceberg, Delta Lake, Hudi)

## Summary
A data lake is files in object storage: cheap and open, but a directory of Parquet files has no transactions, no safe schema changes and no cheap way to find the relevant files. An open table format adds a metadata layer that lists exactly which files make up each version of a table, giving atomic commits, snapshots, deletes and file pruning. A lakehouse is that combination: warehouse-style tables on object storage, readable by many engines.

## Key concepts
- **File format vs table format:** Parquet or ORC lays out rows and columns inside one file. Iceberg, Delta Lake and Hudi define which files are the table.
- **Snapshot:** an immutable version of the table. A commit writes new files, then atomically swaps the pointer to the new metadata.
- **Optimistic concurrency:** writers prepare files independently; the commit fails if a conflicting commit landed first, and the writer retries.
- **Catalog:** maps a table name to its current metadata and provides the atomic swap. Governance and access control live here too.
- **Pruning:** metadata stores partition values and per-file column min/max, so the engine skips files without opening them.
- **Hidden partitioning (Iceberg):** the table stores a transform such as `day(ts)`; queries filter on `ts` and still prune.
- **Copy-on-write vs merge-on-read:** rewrite the file on update, or write a small delete record that readers apply.
- **Deletion vectors:** a compact bitmap of deleted row positions per data file. Iceberg format v3 uses them in place of positional delete files.
- **Compaction and expiry:** merge small files, and drop old snapshots so their files can be deleted.

## When to use / scenarios
- Large analytical data that several engines (Spark, Trino, Flink, DuckDB, a warehouse) must read without copies.
- You need `MERGE`, row deletes for privacy requests ([[privacy-and-pii-handling]]), time travel, or a reproducible training set.
- Change streams landing in the lake ([[change-data-capture]]).
- When NOT: data fits in one database or one warehouse and one team uses it. A managed warehouse, or plain Postgres, is far less to operate ([[data-warehousing-and-olap]]). Not for row-at-a-time transactional access or low-latency point lookups.

## How it works / example

```
catalog:  sales.orders -> metadata v3
metadata v3 -> snapshot 3 -> manifest list -> manifests (file path, partition, min/max per column)
                                                 -> data files: a.parquet, c.parquet, d.parquet
commit:   write e.parquet -> write metadata v4 -> compare-and-swap pointer v3 -> v4 (else retry)
```

The mechanism in miniature: immutable files, snapshots, compare-and-swap commits and min/max pruning.

```python
class Conflict(Exception):
    pass

class Table:
    """files: name -> (min_day, max_day, rows). A snapshot is a tuple of file names."""
    def __init__(self):
        self.files, self.snapshots = {}, [()]

    @property
    def version(self):
        return len(self.snapshots) - 1

    def commit(self, base, add=None, remove=()):
        if base != self.version:                       # the catalog's compare-and-swap
            raise Conflict(f"based on v{base}, table is at v{self.version}")
        for name, rows in (add or {}).items():
            days = [day for day, _ in rows]
            self.files[name] = (min(days), max(days), rows)
        kept = [f for f in self.snapshots[base] if f not in remove]
        self.snapshots.append(tuple(kept + list(add or {})))

    def scan(self, day, version=None):
        names = self.snapshots[self.version if version is None else version]
        opened = [f for f in names if self.files[f][0] <= day <= self.files[f][1]]  # pruning
        return [amount for f in opened for d, amount in self.files[f][2] if d == day], len(opened)

t = Table()
t.commit(0, {"a": [(1, 10), (1, 20)]})
t.commit(1, {"b": [(2, 30)]})
assert t.scan(day=1) == ([10, 20], 1)                  # file b skipped from metadata alone

base = t.version
t.commit(base, {"c": [(3, 40)]})
try:
    t.commit(base, {"d": [(3, 50)]})                   # a second writer based on the same snapshot
    raise AssertionError("must conflict")
except Conflict:
    t.commit(t.version, {"d": [(3, 50)]})              # refresh and retry

t.commit(t.version, {"a2": [(1, 10)]}, remove=["a"])   # copy-on-write delete of one row
assert t.scan(day=1)[0] == [10]
assert t.scan(day=1, version=2)[0] == [10, 20]         # time travel to the old snapshot
print("versions:", t.version)
```

The time-travel assertion is also a warning: deleted rows remain readable, and stored, until the old snapshot expires.

## Trade-offs
- **Iceberg vs Delta vs Hudi:** capabilities overlap heavily. Decide by which one your engines and catalog write natively today, then by operational experience. Hudi leans towards frequent upserts, Delta is strongest around Spark and Databricks, Iceberg has the widest multi-vendor support.
- **Lakehouse vs managed warehouse:** open files and engine choice, against owning compaction, catalog, permissions and tuning.
- **Copy-on-write vs merge-on-read:** fast reads and costly updates, or cheap updates and slower reads until compaction.
- **Commit frequency:** committing every minute gives fresh data, many small files and more commit conflicts; batching gives the reverse.
- **New format version vs compatibility:** newer versions add features, but every reader and writer must support them before you upgrade the table.

## Gotchas
- Reading the directory instead of the table (`read_parquet('s3://lake/orders/*')`) returns deleted, uncommitted and duplicate rows.
- No maintenance job: small files and snapshots pile up until planning is slower than scanning.
- Expiring snapshots deletes the files that time travel, or a long-running reader, still needs.
- A privacy delete is only complete after compaction and snapshot expiry remove the old files.
- Partitioning too finely (by user id, by minute) creates tiny files; partition by what queries filter on.
- Two catalogs pointing at the same table can each believe they own the current version, and lose commits.
- "Supports Iceberg" may mean read-only, or only an older format version. Test your exact engines, including writes and deletes.

## Related
- [[data-warehousing-and-olap]] - columnar storage and star schemas, and the simpler default.
- [[batch-and-stream-processing]] - the jobs that write these tables.
- [[blob-object-storage]] - the storage layer and its request costs.
- [[schema-evolution-and-serialization]] - compatible column changes.
- [[data-quality-and-data-contracts]] - checks before a commit is published.
- [[change-data-capture]] - streaming source changes into the lake.

## References
- Apache Iceberg table specification; Delta Lake transaction log protocol; Apache Hudi documentation.
- Armbrust et al., "Delta Lake: High-Performance ACID Table Storage over Cloud Object Stores" (VLDB 2020).
- Armbrust et al., "Lakehouse: A New Generation of Open Platforms..." (CIDR 2021).
- Google Open Source Blog, "What's new in Apache Iceberg v3?" (2025); AWS, "Working with Apache Iceberg V3".
