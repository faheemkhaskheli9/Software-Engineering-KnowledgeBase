---
title: Data mesh and data products
category: data
tags: [data-mesh, data-product, domain-ownership, federated-governance, analytics, data-platform, data-contracts]
use_cases:
  - "the central data team is a bottleneck and every request waits weeks"
  - "decide whether our company needs a data mesh or a better warehouse"
  - "make product teams responsible for the analytical data they produce"
  - "define what a data product must contain before others may depend on it"
status: draft
last_verified: 2026-12-25
sources:
  - https://martinfowler.com/articles/data-mesh-principles.html
  - "Data Mesh: Delivering Data-Driven Value at Scale (Zhamak Dehghani), 2022"
---

# Data mesh and data products

## Summary
A data mesh is an organisational approach to analytical data. The teams that know a business domain own and publish its data as products, a shared platform makes that cheap, and a small set of global rules is enforced by software. It answers a scaling problem of people: a central team that must understand every source and serve every consumer. It is not a technology you can buy, and a company whose central team keeps up does not need it.

## Key concepts
- **Four principles** (Dehghani): domain ownership of data, data as a product, a self-serve data platform, and federated computational governance.
- **Domain ownership:** the orders team publishes order data for analysis, as it already publishes an API. This borrows bounded contexts from [[domain-driven-design]].
- **Data product:** a dataset together with the code that builds it, its schema, documentation, access policy, quality checks and service levels, all with one named owner.
- **Source-aligned, aggregate and consumer-aligned products:** facts as the domain sees them; combinations across domains; data shaped for one use.
- **Output port:** a stable, versioned way to read the product, such as a table, a set of files or a stream.
- **Self-serve platform:** storage, pipelines, catalogue, lineage and access control offered as a paved road, so that a domain team does not need infrastructure specialists.
- **Federated computational governance:** representatives agree on a few global rules (identifiers, classification, retention), and the platform checks them automatically.
- **Operational and analytical data stay separate:** consumers read published products, never another service's production tables.

## When to use / scenarios
- **Good fit:** many domains, many consumers, a central team with a long queue, and engineers in the domains who can own pipelines.
- **Partial adoption:** publish two or three high-value datasets with contracts and owners, and keep the central warehouse for the rest. This often fixes most of the pain ([[data-quality-and-data-contracts]]).
- **When NOT to:** one product team or a handful of analysts, where a single warehouse with clear ownership of models is simpler ([[data-warehousing-and-olap]]). Also not while basic reliability is missing, or when domain teams get the responsibility without people or time. That version just spreads the backlog around.
- **Not a fix for** unclear business definitions. If finance and sales disagree about what a customer is, decide that first.

## How it works / example
```
 orders team --> [orders.completed v2] --\
 catalog team -> [catalog.products v1] ---+--> [sales.daily_revenue v1] --> dashboards, ML
 finance team -> [finance.fx_rates v1] --/            (aggregate product)
      each: schema + owner + SLO + checks + access policy + docs
 ----------------------------------------------------------------------------
 platform: storage | orchestration | catalogue | lineage | policy checks in CI
 governance: ids, classification, retention, deprecation rules (as code)
```

"Computational" means that a release that breaks the rules cannot be published. A small policy check that would run in every data product's pipeline:

```python
from datetime import timedelta

catalog = {
    "orders.completed": {
        "version": (2, 0), "owner": "team-orders", "freshness": timedelta(hours=1),
        "inputs": [], "consumers": ["sales.daily_revenue"],
        "schema": {"order_id": "string", "customer_email": "string", "total": "decimal"},
        "classification": {"customer_email": "personal"}},
    "sales.daily_revenue": {
        "version": (1, 3), "owner": "team-sales", "freshness": timedelta(hours=6),
        "inputs": ["orders.completed"], "consumers": [],
        "schema": {"day": "date", "revenue": "decimal"}, "classification": {}},
}
SENSITIVE_HINTS = ("email", "phone", "birth")

def check(name, product, catalog):
    errors = [f"missing {k}" for k in ("owner", "freshness", "schema") if not product.get(k)]
    for column in product.get("schema", {}):
        if any(h in column for h in SENSITIVE_HINTS) and column not in product["classification"]:
            errors.append(f"{column}: looks personal but is not classified")
    for dep in product["inputs"]:
        if dep not in catalog:
            errors.append(f"unknown input {dep}")
        elif catalog[dep]["freshness"] > product["freshness"]:
            errors.append(f"promises fresher data than its input {dep}")
    old = catalog.get(name)
    if old:
        broken = [c for c, t in old["schema"].items() if product["schema"].get(c) != t]
        if broken and product["version"][0] <= old["version"][0]:
            errors.append(f"removes or changes {broken} without a new major version; "
                          f"affects {old['consumers']}")
    return errors

assert all(check(n, p, catalog) == [] for n, p in catalog.items())

bad = {**catalog["orders.completed"], "version": (2, 1),
       "schema": {"order_id": "string", "phone": "string", "total": "float"}}
problems = check("orders.completed", bad, catalog)
for p in problems:
    print("-", p)
assert len(problems) == 2 and "daily_revenue" in problems[1]
```

**A practical order of work:**
1. Pick one painful cross-team dataset, name an owner and write its contract.
2. Automate only what that team needed: a template, a catalogue entry and a freshness alert.
3. Repeat with a second domain. Turn what both did by hand into platform features.
4. Write global rules only when two products cannot be joined without one.
5. Track time from request to usable data, the share of datasets with an owner, and broken-contract incidents.

## Trade-offs
- **Domain knowledge or consistency:** owners understand their data and fix it at the source; joining across domains needs agreed identifiers and definitions.
- **Autonomy or cost:** each domain needs data skills, and storage and pipelines get duplicated.
- **Mesh or central team:** the central model gives depth of expertise and one backlog; the mesh trades it for speed in parallel.
- **Mesh and lakehouse are not rivals:** one is about ownership, the other about storage. Many meshes share one lakehouse with a schema per domain ([[lakehouse-and-table-formats]]).

## Gotchas
- Renaming the old pipelines "data products" without an owner, a contract or a service level.
- Exposing operational tables as the product. Internal refactors then break dashboards ([[change-data-capture]] has the same trap).
- Building the whole platform first and looking for users later.
- No funding or on-call arrangement for domain teams, so freshness alerts reach nobody.
- Personal data copied into many products, which makes deletion requests hard to complete ([[privacy-and-pii-handling]]).
- Several products that each define "active user". Name one authoritative source per measure.
- Deleting a product nobody seems to use without checking lineage or announcing a date.

## Related
- [[data-quality-and-data-contracts]] - the contract each data product publishes
- [[data-warehousing-and-olap]] - the central model it extends or replaces
- [[domain-driven-design]] - finding the domain boundaries
- [[lakehouse-and-table-formats]] - common storage underneath
- [[platform-engineering-and-developer-platforms]] - the paved-road idea for software teams

## References
- Zhamak Dehghani, Data Mesh Principles and Logical Architecture: https://martinfowler.com/articles/data-mesh-principles.html
- Zhamak Dehghani, *Data Mesh* (2022)
