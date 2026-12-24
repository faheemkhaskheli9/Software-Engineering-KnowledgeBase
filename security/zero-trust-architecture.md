---
title: Zero trust architecture
category: security
tags: [zero-trust, beyondcorp, identity-aware-proxy, microsegmentation, workload-identity, mtls, spiffe, least-privilege, vpn, device-posture]
use_cases:
  - "stop trusting requests just because they come from the office network or VPN"
  - "replace a VPN for access to internal web apps"
  - "authenticate service-to-service calls without shared API keys"
  - "limit how far an attacker gets after compromising one laptop or container"
status: stable
last_verified: 2026-12-24
sources:
  - https://nvlpubs.nist.gov/nistpubs/specialpublications/NIST.SP.800-207.pdf
  - https://pages.nist.gov/zero-trust-architecture/
  - https://research.google/pubs/beyondcorp-a-new-approach-to-enterprise-security/
  - https://spiffe.io/docs/latest/spiffe-about/overview/
  - https://kubernetes.io/docs/concepts/services-networking/network-policies/
---

# Zero trust architecture

## Summary
Zero trust means that network location grants nothing. Every request to a resource is authenticated, authorized and encrypted, using the identity of the user or workload, the state of the device and the sensitivity of the resource. It replaces the "hard shell, soft inside" model, in which one phished laptop on the VPN can reach everything. It is a set of design rules applied step by step, not a product to install.

## Key concepts
- **No implicit trust:** a private IP address, a VPN session or "it is inside the cluster" is not a credential.
- **Per-request, least-privilege access:** grant one resource, for a short time.
- **Policy decision point (PDP) and policy enforcement point (PEP):** the PDP decides from identity, device and context; the PEP (a proxy, gateway, sidecar or the app) enforces it. These terms are from NIST SP 800-207.
- **Identity-aware proxy (IAP):** a PEP in front of internal web apps: single sign-on, device check, then forward.
- **Workload identity:** a short-lived cryptographic identity per service (a cloud role, or a SPIFFE ID in an X.509 certificate or JWT) in place of a static key.
- **Microsegmentation:** default-deny rules between services, so a breach does not spread.
- **Assume breach:** log decisions, watch for anomalies, keep blast radius small.

## When to use / scenarios
- Remote staff, contractors, several clouds or offices, or a VPN that opens a whole network.
- Internal tools and admin panels protected only by being "internal".
- Many services sharing one API key or having open access to each other.
- When NOT to start big: a five-person company on SaaS gets most of the value from SSO, phishing-resistant MFA, managed devices and no public admin endpoints. A service mesh can wait.

## How it works / example
Adoption order that pays off early:

1. **Inventory** users, devices, apps, data and the flows between them.
2. **One identity provider** with phishing-resistant MFA ([[passkeys-and-webauthn]]) for people.
3. **Identity-aware proxy** in front of internal web apps, one at a time; retire VPN access per app.
4. **Workload identity and mTLS** between services; remove long-lived keys ([[secrets-management]]).
5. **Default-deny network policy**, first in log-only mode if your network plugin has one (the Kubernetes API does not), then enforced.
6. **Continuous signals:** device posture, session re-evaluation, central decision logs.

```
user + device --> [PEP: proxy] --allow--> app --mTLS(id=orders)--> [PEP] --> payments
                      |  ^                                          ^
                      v  | decision                                 | default deny, orders may call
                 [PDP: policy] <- IdP, device inventory, risk       | POST /charges only
```

A minimal decision function. Note what is absent: the source IP address.

```python
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)

@dataclass(frozen=True)
class Request:
    subject: str                    # verified identity: "user:ann" or "workload:orders"
    groups: frozenset
    resource: str
    action: str
    mfa: str = "none"               # none | otp | phishing-resistant
    device_ok: bool = False         # managed, patched, disk encrypted
    auth_time: datetime = NOW       # default for brevity; make it required in real code

POLICY = [
    # who, resource, actions, minimum MFA, needs a healthy device, maximum age of the login
    ("group:support", "crm", {"read"}, "otp", True, timedelta(hours=12)),
    ("group:finance", "payouts", {"read", "approve"}, "phishing-resistant", True, timedelta(minutes=15)),
    ("workload:orders", "payments", {"charge"}, None, False, timedelta(minutes=60)),
]
STRENGTH = {"none": 0, "otp": 1, "phishing-resistant": 2}

def decide(r):
    reason = "no matching rule"                                     # default deny
    for who, resource, actions, mfa, device, max_age in POLICY:
        if who not in {r.subject, *(f"group:{g}" for g in r.groups)} or resource != r.resource \
                or r.action not in actions:
            continue
        if mfa and STRENGTH[r.mfa] < STRENGTH[mfa]:
            reason = f"needs {mfa} MFA"
        elif device and not r.device_ok:
            reason = "device not compliant"
        elif NOW - r.auth_time > max_age:
            reason = "login too old, re-authenticate"
        else:
            return True, "allowed"
    return False, reason

support = Request("user:ann", frozenset({"support"}), "crm", "read", "otp", True)
assert decide(support) == (True, "allowed")
assert decide(Request("user:ann", frozenset({"support"}), "crm", "read", "otp", False))[1] == "device not compliant"
assert decide(Request("user:ann", frozenset({"support"}), "payouts", "read", "otp", True))[1] == "no matching rule"
stale = Request("user:bo", frozenset({"finance"}), "payouts", "approve", "phishing-resistant", True, NOW - timedelta(hours=1))
assert decide(stale)[1].startswith("login too old")
assert decide(Request("workload:orders", frozenset(), "payments", "charge"))[0]
assert not decide(Request("workload:web", frozenset(), "payments", "charge"))[0]      # inside the network, still denied
print("ok")
```

## Trade-offs
- **Proxy vs in-app enforcement:** a proxy covers legacy apps uniformly but only sees routes; object-level rules stay in the app ([[api-security]]).
- **Service mesh vs library or cloud identity:** a mesh gives mTLS everywhere without code changes and adds a component to run on every call path ([[api-gateway-and-service-mesh]]).
- **Strictness vs friction:** constant prompts cause fatigue. Re-authenticate for sensitive actions, and rely on device signals for the rest.
- **Fail closed vs fail open:** closed is safer, but makes the PDP a critical dependency. Cache recent decisions briefly and keep an audited break-glass path.

## Gotchas
- Buying a "zero trust" product while the origin server stays reachable directly: the proxy is bypassed. Accept traffic only from the proxy and verify its signed identity header.
- Trusting `X-User` headers that any client inside the network can set.
- mTLS alone authenticates the service and authorizes nothing: every workload with a certificate can still call everything.
- Kubernetes NetworkPolicy objects do nothing unless the network plugin enforces them.
- Forgetting non-human access: CI runners, backups, vendor agents and service accounts often keep the broadest rights.
- Enforcing segmentation without a log-only phase breaks the undocumented flow nobody mentioned.
- Leaving the VPN running "for a while" keeps the old attack path open indefinitely.

## Related
- [[authentication-and-sessions]] - establishing user identity.
- [[authorization-models]] - expressing the policy.
- [[secrets-management]] - replacing static keys with workload identity.
- [[api-gateway-and-service-mesh]] - common enforcement points.
- [[threat-modeling]] - deciding which flows to protect first.
- [[kubernetes-basics]] - network policies and service accounts.

## References
- NIST SP 800-207, *Zero Trust Architecture* (2020); NIST SP 1800-35, *Implementing a Zero Trust Architecture* (2025).
- Ward and Beyer, "BeyondCorp: A New Approach to Enterprise Security" (Google, 2014).
- SPIFFE overview; Kubernetes documentation, "Network Policies".
