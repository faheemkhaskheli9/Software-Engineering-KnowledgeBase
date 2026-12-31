---
title: Multi-tenant AI platform architecture
category: architecture
tags: [multi-tenancy, ai-platform, isolation, tenant-quotas, cache-salt, authorization, budget, noisy-neighbor]
use_cases:
  - "serve several organizations without leaking prompts or cached results across tenants"
  - "enforce per tenant AI usage budgets and quotas under concurrent requests"
  - "choose shared or dedicated model serving based on isolation requirements"
status: draft
last_verified: 2026-12-31
sources:
  - https://kubernetes.io/docs/concepts/security/multi-tenancy/
  - https://kubernetes.io/docs/concepts/policy/resource-quotas/
  - https://docs.vllm.ai/en/latest/usage/security/
  - https://docs.vllm.ai/en/latest/design/prefix_caching/
---

# Multi-tenant AI platform architecture

## Summary
A multi-tenant AI platform shares infrastructure across organizations while keeping identity, data, model permissions, costs and service limits isolated. Choose explicit isolation boundaries for each layer rather than assuming a shared namespace, model or GPU is inherently safe.

## Key concepts
- **Identity:** resolve tenant from verified identity and membership; never trust a client-supplied tenant identifier alone. Carry tenant and purpose through service credentials, tools, jobs and storage authorization.
- **Control plane:** provision tenant configuration, supported model versions, policies, keys, quotas, residency and retention; separate its privileged credentials from the inference data plane.
- **Data plane:** authorize resources at every access, including retrieval, vector filters, tool outputs, object URLs, queues, logs and backups. Enforce isolation before searching or accessing data, not by hiding results afterward.
- **Resource and budget boundaries:** per-tenant rate, concurrency, token and cost reservations; global queue limits; separate interactive and batch pools; immutable usage records and settlement against actual consumption.
- **Cache isolation:** prefix caching can expose timing differences across trust boundaries. Where supported, assign an unpredictable server-managed per-trust-group cache salt; do not forward arbitrary client salt. Disable shared cache reuse or use dedicated serving when stronger boundaries are necessary.
- **Infrastructure isolation:** use workload identity, RBAC, network policy (with enforcing CNI), resource quotas and pod security; namespaces alone do not create hard isolation. Dedicated nodes or clusters are justified for mutually untrusted code or stricter contractual requirements.

## When to use / scenarios
Use when SaaS customers, internal departments or partner organizations share a model gateway. Prefer dedicated serving and data stores when required by threat model, residency or contractual controls; a single-user prototype can postpone provisioning automation but should still isolate secrets.

## How it works / example
```text
verified identity -> tenant policy gateway -> model / tool authorization
                  -> atomic quota and budget reservation
                  -> tenant-scoped retrieval and approved serving pool
                  -> usage settlement, restricted audit and telemetry
```

This standalone in-memory SQLite example uses an already-authenticated tenant identity, integer budget units, and an atomic conditional update. A reservation key is scoped to a tenant; retries with a different amount are rejected. Real services must persist records and use transaction isolation/locking appropriate for repeated concurrent calls. Settlement after verified completion, reservation expiry and unknown provider outcomes need explicit reconciliation.

```python
import sqlite3

db = sqlite3.connect(":memory:")
db.executescript("""
CREATE TABLE budget(tenant TEXT PRIMARY KEY, remaining INTEGER NOT NULL);
CREATE TABLE reservations(
  tenant TEXT, operation TEXT, units INTEGER NOT NULL,
  PRIMARY KEY(tenant, operation)
);
INSERT INTO budget VALUES ('A', 10), ('B', 3);
""")

def reserve(verified_tenant, operation, units):
    if type(units) is not int or units <= 0:
        raise ValueError("positive integer units required")
    with db:
        # Write first to serialize duplicate admissions in this SQLite demo.
        added = db.execute(
            "INSERT INTO reservations VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
            (verified_tenant, operation, units)
        ).rowcount
        if not added:
            row = db.execute(
                "SELECT units FROM reservations WHERE tenant=? AND operation=?",
                (verified_tenant, operation)
            ).fetchone()
            return row == (units,)
        changed = db.execute(
            "UPDATE budget SET remaining=remaining-? WHERE tenant=? AND remaining>=?",
            (units, verified_tenant, units)
        ).rowcount
        if not changed:
            db.execute("DELETE FROM reservations WHERE tenant=? AND operation=?",
                       (verified_tenant, operation))
            return False
        return True

assert reserve("A", "op1", 7)
assert reserve("A", "op1", 7)
assert not reserve("A", "op1", 6)
assert reserve("B", "op1", 3)  # distinct tenant, same operation identifier
assert not reserve("B", "op2", 1)
assert not reserve("unknown", "op1", 1)
assert db.execute("SELECT * FROM budget ORDER BY tenant").fetchall() == [("A", 3), ("B", 0)]
```

Before release, test forged tenant IDs, revoked membership, shared cache hits, cross-tenant search, replayed tool calls, budget races, noisy neighbors, data deletion and tenant-scoped restores. Verify that audit readers cannot inspect another tenant's prompts and that only authorized personnel can access sensitive operational evidence.

## Trade-offs
- Shared infrastructure reduces idle cost and simplifies updates but expands blast radius and noisy-neighbor risk.
- Dedicated model replicas and databases simplify isolation assurance but increase provisioning and operating cost.
- Per-tenant cache isolation decreases reuse while reducing cross-tenant timing leakage.
- Conservative quota reservation prevents overspending but unused reservations temporarily reduce available capacity.

## Gotchas
- Model prompts and tool arguments are untrusted data, not authorization evidence.
- A shared vector collection without enforced tenant authorization risks leaking document content or metadata.
- Cache keys must include tenant/trust group, model and relevant policy version; secret prefix salts are not general access control.
- Never report tenant identifiers, raw prompts or tool credentials in unrestricted metrics labels or logs.
- On ambiguous provider completion, avoid blindly refunding reservations or retrying expensive calls; reconcile usage.

## Related
- [[authorization-models]] - resource ownership and authorization enforcement.
- [[privacy-and-pii-handling]] - retention and data protection.
- [[scalable-ai-inference-architecture]] - routing and admission.
- [[gpu-cluster-scheduling]] - capacity isolation.
- [[durable-execution-and-workflow-engines]] - crash-safe activity and usage reconciliation.
- [[rate-limiting]] - per-tenant traffic limits.

## References
- Kubernetes multi-tenancy and resource quota documentation (see sources).
- vLLM security guidance and prefix caching design (see sources).
