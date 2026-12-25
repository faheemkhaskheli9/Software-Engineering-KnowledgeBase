---
title: API security (OWASP API Security Top 10)
category: security
tags: [api-security, owasp-api-top-10, bola, idor, broken-authentication, mass-assignment, ssrf, rate-limiting, object-level-authorization, api-inventory]
use_cases:
  - "review a REST or GraphQL API for security problems before launch"
  - "a user can read another customer's record by changing an id in the URL"
  - "stop bots from abusing signup, checkout or an expensive endpoint"
  - "write automated tests that catch missing authorization checks"
status: stable
last_verified: 2026-12-24
sources:
  - https://owasp.org/API-Security/editions/2023/en/0x11-t10/
  - https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/
  - https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html
  - https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html
  - https://cheatsheetseries.owasp.org/cheatsheets/GraphQL_Cheat_Sheet.html
---

# API security (OWASP API Security Top 10)

## Summary
APIs expose object ids and business actions directly, so their typical flaws are not injection but missing checks: the caller is logged in, yet nobody asked whether this object, field or action is theirs. The OWASP API Security Top 10 (2023 is the current edition as of December 2026) ranks these risks. The core defence is deny-by-default authorization on every object and field, close to the data, proven by tests that act as another user.

## Key concepts
- **BOLA (broken object level authorization, also IDOR):** a valid user passes someone else's id. First on the list.
- **Object property level authorization:** returning fields the caller must not see, or accepting fields they must not set (mass assignment).
- **Function level authorization:** a normal user reaches an admin operation.
- **Unrestricted resource consumption:** no limits on rate, page size, payload, query depth or paid third-party calls.
- **Sensitive business flows:** each request is legitimate and the automation is the abuse (ticket scalping, mass signup).
- **API inventory:** you cannot protect the old version, debug host or undocumented endpoint you forgot.
- **Authentication is not authorization:** a valid token says who is calling, not what they may touch.

## When to use / scenarios
- Any API reachable by browsers, mobile apps, partners or agents, including "internal" APIs that a single-page app calls.
- Design review of a new endpoint: ask "whose object is this, which fields, which role, how often?"
- Use together with the general web list, [[owasp-top-10]]. For how to model permissions, see [[authorization-models]]; for how to design the threat review, see [[threat-modeling]].

## How it works / example

| Risk (2023) | Main defence |
|---|---|
| API1 Broken Object Level Authorization | Scope every query by the caller: `WHERE id = ? AND tenant_id = ?` |
| API2 Broken Authentication | Proven identity provider, short-lived tokens, limits on login and reset |
| API3 Broken Object Property Level Authorization | Explicit response and input schemas per role |
| API4 Unrestricted Resource Consumption | Rate, size, page, depth and time limits; spend alerts |
| API5 Broken Function Level Authorization | Deny by default; role check on every route |
| API6 Unrestricted Access to Sensitive Business Flows | Per-account limits, bot signals, step-up checks |
| API7 Server Side Request Forgery | Allowlist destinations, block internal addresses and redirects |
| API8 Security Misconfiguration | Hardened defaults, strict CORS, no verbose errors |
| API9 Improper Inventory Management | Generated API catalog; retire old versions and hosts |
| API10 Unsafe Consumption of APIs | Validate and time-limit partner responses like user input |

Put the ownership rule in the data access layer, so a handler cannot forget it, and use allowlist schemas for input and output:

```python
from dataclasses import dataclass

@dataclass(frozen=True)
class Caller:
    user_id: str
    tenant_id: str
    role: str = "member"

class NotFound(Exception): ...
class Forbidden(Exception): ...
class Invalid(Exception): ...

DB = {
    "inv_1": {"id": "inv_1", "tenant_id": "acme", "total": 100, "status": "open", "note": "", "margin": 40},
    "inv_2": {"id": "inv_2", "tenant_id": "globex", "total": 900, "status": "open", "note": "", "margin": 10},
}

class Invoices:
    """Cannot be built without a caller, so there is no unscoped query to reach for."""
    READ = {"member": ("id", "total", "status", "note"), "admin": ("id", "total", "status", "note", "margin")}
    WRITE = {"member": {"note"}, "admin": {"note", "status"}}

    def __init__(self, caller):
        self.caller = caller

    def _row(self, invoice_id):
        row = DB.get(invoice_id)
        if row is None or row["tenant_id"] != self.caller.tenant_id:
            raise NotFound(invoice_id)                      # do not reveal that it exists
        return row

    def get(self, invoice_id):
        row = self._row(invoice_id)
        return {k: row[k] for k in self.READ[self.caller.role]}

    def update(self, invoice_id, changes):
        row, allowed = self._row(invoice_id), self.WRITE[self.caller.role]
        if set(changes) - {"note", "status"}:
            raise Invalid(f"unknown or read-only fields: {sorted(set(changes) - {'note', 'status'})}")
        if set(changes) - allowed:
            raise Forbidden(f"role {self.caller.role} cannot set {sorted(set(changes) - allowed)}")
        row.update(changes)

def denied(error, fn, *args):
    try:
        fn(*args)
    except error:
        return True
    return False

ann, eve = Caller("ann", "acme"), Caller("eve", "globex")
assert "margin" not in Invoices(ann).get("inv_1")                               # API3, read side
assert denied(Invalid, Invoices(ann).update, "inv_1", {"tenant_id": "globex"})  # API3, mass assignment
assert denied(Forbidden, Invoices(ann).update, "inv_1", {"status": "paid"})     # API3, field not for this role
# The test every endpoint needs: same request, different tenant.
for action in (Invoices(eve).get, lambda i: Invoices(eve).update(i, {"note": "x"})):
    assert denied(NotFound, action, "inv_1")                                    # API1
print("authorization matrix holds")
```

Generate that last test for every route: call it as the owner, as another user, as another tenant and anonymously, and fail the build when a route has no expected result.

## Trade-offs
- **Gateway vs service checks:** a gateway handles tokens, coarse scopes and rate limits well, but does not know who owns invoice 1. Object checks stay in the service ([[api-gateway-and-service-mesh]]).
- **404 vs 403:** 404 hides existence, 403 is easier to debug. Use 404 across tenants and 403 inside one.
- **Database row-level security vs application scoping:** RLS also catches forgotten filters, but needs the caller's identity set on every pooled connection and is harder to debug. Sensitive multi-tenant systems use both.
- **Strict unknown-field rejection vs lenient clients:** rejecting catches attacks and typos; ignoring is friendlier when clients evolve ([[input-validation-and-parsing]]).

## Gotchas
- Random UUIDs are not authorization: ids leak through logs, referrers and shared links.
- Nested and bulk routes: `/users/1/orders/9` checks user 1 and forgets that order 9 is someone else's; a batch endpoint checks only the first id.
- GraphQL: one endpoint and many objects. Check in resolvers, and limit depth, aliases and batching ([[graphql]]).
- Hiding fields in the UI while the JSON still contains them.
- Serializing ORM objects directly, so a new column is public the day it is added.
- Rate limiting by IP only: attackers rotate addresses and offices share one. Limit by account and key as well ([[rate-limiting]]).
- Exports, search, file downloads, websockets and webhooks are endpoints too and often miss the checks.
- An old mobile API version stays online for years without the new checks.

## Related
- [[owasp-top-10]] - the general web application list.
- [[authorization-models]] - RBAC, ABAC and relationship-based permissions.
- [[authentication-and-sessions]] - establishing who the caller is.
- [[input-validation-and-parsing]] - schemas at the boundary.
- [[rate-limiting]] - algorithms behind API4 and API6.
- [[rest-api-design]] - the resource model these checks protect.
- [[choosing-a-multi-tenancy-model]] - tenant isolation options.
- [[regular-expressions]] - avoiding ReDoS in input validation

## References
- OWASP API Security Top 10, 2023 edition, including API1:2023.
- OWASP Cheat Sheet Series: REST Security, Authorization, GraphQL.
