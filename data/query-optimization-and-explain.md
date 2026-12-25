---
title: Query optimization and reading EXPLAIN plans
category: data
tags: [query-optimization, explain, explain-analyze, query-planner, sequential-scan, join-algorithms, table-statistics, sargable, postgresql, slow-query]
use_cases:
  - "a query is slow and I need to read its EXPLAIN plan to find out why"
  - "the planner does a sequential scan although an index exists"
  - "a query was fast last month and suddenly got slow without a code change"
  - "decide between adding an index, rewriting the query and changing the schema"
status: stable
last_verified: 2026-12-24
applies_to: ["python >=3.10", "postgresql >=10"]
sources:
  - https://www.postgresql.org/docs/current/using-explain.html
  - https://www.postgresql.org/docs/current/sql-explain.html
  - https://www.postgresql.org/docs/current/planner-stats.html
  - https://www.postgresql.org/docs/current/pgstatstatements.html
  - https://www.sqlite.org/eqp.html
  - https://use-the-index-luke.com/
---

# Query optimization and reading EXPLAIN plans

## Summary
A SQL query says what you want; the planner picks how to get it by estimating the cost of alternatives from table statistics. A slow query is usually a bad access path (no usable index), a wrong row estimate (stale or missing statistics), or simply too much work requested. `EXPLAIN` shows the chosen plan and `EXPLAIN ANALYZE` runs it and shows where time and rows actually went, so you fix the cause instead of guessing at indexes.

## Key concepts
- **Plan tree:** read from the innermost node outwards; children feed rows to parents.
- **Scans:** *sequential* reads the whole table; *index* finds rows through an index then visits the table; *index-only* answers from the index alone; *bitmap* collects matches first, then reads table pages in order.
- **Joins:** *nested loop* is good when the outer side is small and the inner side is indexed; *hash join* for large unsorted inputs with equality; *merge join* for inputs already sorted on the key.
- **Estimated vs actual rows:** the most useful comparison in a plan. When they differ by orders of magnitude, every decision above that node is suspect.
- **Selectivity:** an index helps when it removes most rows. For a filter matching a large share of the table a sequential scan is the right plan, not a bug.
- **Sargable predicate:** a condition the index can use directly. `created_at >= '2026-01-01'` is; `date(created_at) = '2026-01-01'` is not, unless an expression index exists.
- **Statistics:** sampled per column. Correlated columns are assumed independent unless you create extended statistics.

## When to use / scenarios
- One endpoint or report is slow, or database CPU or I/O is high: rank statements by total time first (`pg_stat_statements`), then explain the top ones.
- A plan flipped after data growth, a bulk load or an upgrade.
- Before adding an index to a write-heavy table: prove that the plan will use it.
- When NOT: many fast queries per request is an application problem, see [[orm-and-n-plus-one]]. Waiting for a connection or a lock is not a plan problem either, see [[database-connection-pooling]] and [[transactions-and-isolation-levels]]. Large analytical scans belong in a column store ([[data-warehousing-and-olap]]).

## How it works / example
Workflow: find the statement, run it with real parameter values and production-like data, find the node with the most time or the worst estimate, change one thing, and measure again.

```
EXPLAIN (ANALYZE, BUFFERS) SELECT * FROM orders WHERE customer_id = 42 AND status = 'open';

Seq Scan on orders  (cost=0.00..18334.00 rows=5 width=97) (actual time=0.03..61.2 rows=4 loops=1)
  Filter: ((customer_id = 42) AND (status = 'open'))
  Rows Removed by Filter: 999996        <- read a million rows to return 4: index candidate
```

Illustrative output. `ANALYZE` executes the statement: wrap a write in `BEGIN; ... ROLLBACK;`. PostgreSQL 18 includes buffer counts with `ANALYZE` by default; ask for `BUFFERS` explicitly on older versions.

The same reasoning, runnable with SQLite's simpler plans:

```python
import sqlite3

db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INT, status TEXT, created_at TEXT, total INT)")
db.executemany("INSERT INTO orders (customer_id, status, created_at, total) VALUES (?, ?, ?, ?)",
               ((i % 5000, "open" if i % 50 == 0 else "done", f"2026-{i % 12 + 1:02}-01", i) for i in range(50_000)))

def plan(sql):
    return " | ".join(row[3] for row in db.execute("EXPLAIN QUERY PLAN " + sql))

query = "SELECT total FROM orders WHERE customer_id = 42 AND created_at >= '2026-06-01'"
assert plan(query).startswith("SCAN")                       # whole table

# Equality column first, range column second.
db.execute("CREATE INDEX orders_cust_date ON orders (customer_id, created_at)")
db.execute("ANALYZE")                                       # refresh statistics
assert "USING INDEX orders_cust_date" in plan(query)

# Not sargable: a function on the column hides it from the index range.
wrapped = "SELECT total FROM orders WHERE customer_id = 42 AND substr(created_at, 1, 7) = '2026-06'"
assert "created_at>" not in plan(wrapped) and "created_at>" in plan(query)

# Covering index: the table is never visited.
db.execute("CREATE INDEX orders_cover ON orders (customer_id, created_at, total)")
assert "COVERING INDEX" in plan(query)
print(plan(query))
```

| Plan symptom | Likely cause | Fix |
|---|---|---|
| Seq scan, many rows removed by filter | No index on a selective filter | Index equality columns first, then the range or sort column |
| Index exists but is unused | Function or cast on the column, type mismatch, leading `%`, low selectivity | Rewrite the predicate, use an expression index, or accept the scan |
| Estimate far from actual | Stale or correlated statistics | `ANALYZE`, a higher statistics target, extended statistics |
| Nested loop with a huge `loops` count | Underestimated outer side | Fix the estimate; index the inner join key |
| Sort or hash spills to disk | Result larger than working memory | Fewer rows or columns, an index that provides the order, more `work_mem` for that session |
| Fast plan, slow request | Lock wait, network, or too many rows returned | Look outside the plan |

## Trade-offs
- **Index vs rewrite:** an index helps every similar read but slows each write and takes memory; a rewrite is free at runtime but only fixes one query.
- **Wide covering index vs narrow index:** covering avoids table reads, but is larger and is updated more often.
- **Trust the planner vs force a plan:** hints and disabled scan types fix today's plan and block better ones as data changes. Prefer correcting statistics.
- **Precompute vs optimize:** when the query must aggregate millions of rows per request, a summary table or materialized view beats any plan; you pay with staleness ([[caching-strategies]]).

## Gotchas
- Testing on a small development database: with few rows the planner rightly prefers a scan, so you learn nothing.
- In PostgreSQL, a node's `actual time` and `rows` are averages per loop; multiply by `loops`.
- `cost` is in arbitrary planner units, not milliseconds.
- Prepared statements may switch to a generic plan that suits the average parameter and is bad for a skewed one.
- `LIMIT` with `ORDER BY` can tempt the planner to walk the sort index hoping to find matches early, which is slow when matches are rare.
- `SELECT *` defeats index-only scans, and `OFFSET` reads and throws away every skipped row ([[pagination-filtering-sorting]]).
- `CREATE INDEX` blocks writes in PostgreSQL unless you add `CONCURRENTLY` ([[schema-migrations]]).

## Related
- [[database-indexing]] - index types and column order in depth.
- [[orm-and-n-plus-one]] - when the number of queries is the problem, not their plans.
- [[storage-engines-btree-lsm]] - why page reads and write amplification cost what they do.
- [[pagination-filtering-sorting]] - keyset pagination instead of deep offsets.
- [[observability-logs-metrics-traces]] - finding which query a slow request spent its time in.

## References
- PostgreSQL documentation: "Using EXPLAIN", "EXPLAIN", "Statistics Used by the Planner", "pg_stat_statements".
- SQLite documentation: "EXPLAIN QUERY PLAN".
- Markus Winand, *SQL Performance Explained* / use-the-index-luke.com.
