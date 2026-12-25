---
title: Compliance for engineers (SOC 2, ISO 27001, PCI DSS)
category: security
tags: [compliance, soc2, iso-27001, pci-dss, audit, controls, evidence, governance]
use_cases:
  - "an enterprise customer asks for our SOC 2 report before signing"
  - "decide between SOC 2 and ISO 27001 as a start-up"
  - "find out what engineers must actually change to pass an audit"
  - "keep card data out of our systems so the PCI scope stays small"
  - "collect audit evidence without weeks of screenshots"
status: draft
last_verified: 2026-12-25
sources:
  - https://auditboard.com/blog/soc-2-type-1-vs-type-2
  - https://quality.arc42.org/standards/soc-2
  - https://secureframe.com/blog/soc-2-type-ii
  - https://blog.ansi.org/anab/iso-iec-27001-2013-2022-comparison/
  - https://secureframe.com/hub/iso-27001/controls
  - https://blog.pcisecuritystandards.org/just-published-pci-dss-v4-0-1
  - https://blog.pcisecuritystandards.org/now-is-the-time-for-organizations-to-adopt-the-future-dated-requirements-of-pci-dss-v4-x
  - https://blog.pcisecuritystandards.org/important-updates-announced-for-merchants-validating-to-self-assessment-questionnaire-a
---

# Compliance for engineers (SOC 2, ISO 27001, PCI DSS)

## Summary
A compliance framework asks two questions: which controls do you say you have, and can you prove they ran? For engineers most of the answer is ordinary good practice: reviewed changes, individual access with least privilege, logs, tested backups, patched dependencies and an incident process. The added work is evidence. Build controls into the pipeline so that proof is a by-product, and reduce scope, since systems that never touch sensitive data need far less. This is engineering background, not legal or audit advice.

## Key concepts
- **SOC 2:** an attestation report by an independent accountant against the AICPA Trust Services Criteria: security (always included), availability, processing integrity, confidentiality and privacy. It is a report, not a certificate.
- **Type 1 and Type 2:** Type 1 checks that controls are suitably designed at one point in time. Type 2 checks that they also operated over a period, commonly 3 to 12 months.
- **ISO/IEC 27001:** a certifiable standard for an information security management system. The 2022 edition lists 93 reference controls in Annex A: 37 organisational, 8 people, 14 physical and 34 technological. The **Statement of Applicability** gives the reason each one is included or excluded.
- **PCI DSS:** contractual rules for anyone who stores, processes or transmits card data, or can affect its security. Version 4.0.1 has been the only active one since the end of 2024, and the requirements that had a future date took effect on 31 March 2025.
- **Control:** a rule plus the mechanism behind it. "All production changes are reviewed" is the rule; branch protection is the mechanism.
- **Evidence:** records showing the control ran: pull requests, access reviews, tickets, configuration snapshots.
- **Scope:** the systems, people and suppliers the framework covers. Shrinking it is the cheapest control of all.
- **Exception:** a case where a control did not operate. Auditors expect some; they look at whether you noticed, explained and fixed it.

## When to use / scenarios
- **Selling software to companies in the US:** customers usually ask for SOC 2. Start with security only; add criteria when customers ask for them.
- **Selling in Europe or to international tenders:** ISO 27001 is often the recognised name. The control sets overlap heavily, so map one internal control to both.
- **Taking card payments:** use a provider's hosted page or fields so card numbers never reach your servers. Merchants who may use the short questionnaire SAQ A must also confirm that their page is not open to script attacks.
- **Personal or health data:** laws such as GDPR apply regardless of any certificate ([[privacy-and-pii-handling]]).
- **When NOT to start:** before anyone asks for it and while the basics are missing. First fix access, backups and patching. Do not claim a status that you do not hold; "SOC 2 compliant" without a report is a claim customers will check.

## How it works / example
```
1 choose framework and scope -> 2 gap assessment -> 3 implement controls + owners
   -> 4 collect evidence automatically -> 5 internal check -> 6 observation period / audit
   -> 7 fix exceptions, repeat every cycle
```

What the common control areas mean for an engineering team:

| Area | Mechanism | Evidence that already exists |
|---|---|---|
| Change management | protected branches, review, CI | pull requests, build logs |
| Access | single sign-on, MFA, roles, expiry | identity provider export, review tickets |
| Joiners and leavers | automated deprovisioning | HR date compared with disable date |
| Vulnerabilities | scanning with fix deadlines | findings with opened and closed dates |
| Logging and monitoring | central logs, alerts | retention settings, incident records |
| Recovery | backups and restore tests | restore test reports |
| Suppliers | inventory and yearly review | their reports, your notes |

Continuous checks replace the yearly scramble. This evaluates two controls over the whole population of records and lists exceptions, which is what an auditor would sample:

```python
from datetime import date, timedelta

changes = [
    {"id": 101, "author": "ana", "approvers": ["bo"], "ci": "passed", "emergency": None},
    {"id": 102, "author": "bo", "approvers": ["bo"], "ci": "passed", "emergency": None},
    {"id": 103, "author": "cy", "approvers": [], "ci": "passed", "emergency": "INC-7"},
]
leavers = {"dee": date(2026, 11, 2), "eli": date(2026, 11, 20)}
disabled = {"dee": date(2026, 11, 2)}
exceptions_approved = {("change", 103): "reviewed after INC-7"}

def change_control(changes):
    """Every production change has a passing build and approval by someone else."""
    for c in changes:
        if c["ci"] != "passed":
            yield ("change", c["id"]), "build did not pass"
        elif not set(c["approvers"]) - {c["author"]}:
            yield ("change", c["id"]), "no independent approval"

def leaver_control(leavers, disabled, today, max_days=1):
    for person, left in leavers.items():
        closed = disabled.get(person)
        if (closed or today) - left > timedelta(days=max_days):
            yield ("leaver", person), f"account open {((closed or today) - left).days} days"

def report(findings):
    return [(key, why, exceptions_approved.get(key, "OPEN")) for key, why in findings]

rows = report([*change_control(changes),
               *leaver_control(leavers, disabled, today=date(2026, 11, 25))])
for row in rows:
    print(row)
assert [r[0] for r in rows if r[2] == "OPEN"] == [("change", 102), ("leaver", "eli")]
assert rows[1][2].startswith("reviewed")          # handled exception, with a written reason
```

Run such checks daily, store the output with a timestamp where engineers cannot edit it, and open a ticket for each open row. The ticket is evidence too.

**Write policies you follow.** "Critical vulnerabilities are fixed within 7 days" is audited as written. If the real number is 14, write 14 or change the practice.

## Trade-offs
- **Type 1 first or straight to Type 2:** Type 1 gives sales something sooner and costs an extra audit; many customers will still ask for Type 2.
- **Compliance automation product or your own scripts:** products bring connectors and templates; they also bring generic policies that may not describe you.
- **Narrow or wide scope:** narrow is cheaper and faster, but customers read the system description and may reject a report that leaves out the product they buy.
- **Strict controls or speed:** two-person review slows emergencies. Define a break-glass path with review afterwards instead of pretending that emergencies never happen.

## Gotchas
- Treating the report as proof of security. It covers the stated controls, scope and period, and nothing else. Keep [[threat-modeling]] going.
- Shared admin accounts, which make every access record meaningless.
- Log retention shorter than the audit period, so the evidence is gone when it is requested.
- Forgetting laptops, CI systems and third-party tools that hold production credentials ([[secrets-management]]).
- Copies of production data in staging or in analysts' files bring those systems into scope.
- Card numbers in logs, support tickets or call recordings ([[design-payment-system]]).
- Asking for a customer's trust with a report that ended a year ago. Plan periods without gaps.

## Related
- [[audit-logs-and-temporal-data]] - records that hold up as evidence
- [[authorization-models]] - least privilege and access reviews
- [[privacy-and-pii-handling]] - legal duties for personal data
- [[software-supply-chain-security]] - provenance and vulnerability controls
- [[ci-cd-pipelines]] - where change control is enforced

## References
- AuditBoard, SOC 2 Type 1 vs Type 2: https://auditboard.com/blog/soc-2-type-1-vs-type-2
- arc42 quality model, SOC 2: https://quality.arc42.org/standards/soc-2
- ANSI, ISO/IEC 27001:2013 and 2022 compared: https://blog.ansi.org/anab/iso-iec-27001-2013-2022-comparison/
- PCI SSC, PCI DSS v4.0.1: https://blog.pcisecuritystandards.org/just-published-pci-dss-v4-0-1
- PCI SSC, SAQ A changes: https://blog.pcisecuritystandards.org/important-updates-announced-for-merchants-validating-to-self-assessment-questionnaire-a
