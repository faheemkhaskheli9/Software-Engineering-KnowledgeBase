---
title: Requirements and design docs
category: practices
tags: [requirements, design-doc, rfc, prd, non-functional-requirements, quality-attributes, acceptance-criteria, user-stories, spec, scope]
use_cases:
  - "turn a vague request into requirements a team or a coding agent can build from"
  - "write a design doc or RFC before a large change"
  - "make 'fast, scalable and secure' measurable"
  - "agree on what is out of scope before starting"
status: stable
last_verified: 2026-12-24
sources:
  - https://www.industrialempathy.com/posts/design-docs-at-google/
  - https://alistairmavin.com/ears/
  - https://quality.arc42.org/
  - https://www.rfc-editor.org/rfc/rfc2119
  - "Software Requirements, Karl Wiegers and Joy Beatty, 3rd ed., 2013"
  - "Software Architecture in Practice, Bass, Clements, Kazman (quality attribute scenarios)"
---

# Requirements and design docs

## Summary
Requirements say what must be true when the work is done; a design doc says how you intend to get there, and why that way and not another. Writing both before building is the cheapest point at which to find a misunderstanding. The document should be as short as the risk allows: a paragraph for a small feature, a few pages for a change that is costly to reverse. The same text is now also the best input for an AI coding agent.

## Key concepts
- **Problem before solution:** who has which problem, how often, and how will we know it is solved.
- **Functional requirement:** behaviour. **Quality attribute (non-functional requirement):** how well it does it: latency, availability, security, cost, operability.
- **Quality attribute scenario:** makes a quality testable: source, stimulus, artifact, environment, response, response measure.
- **Acceptance criteria:** checkable conditions, often Given/When/Then ([[tdd-and-bdd]]).
- **EARS patterns:** fixed sentence forms, for example "When <event>, the <system> shall <response>" and "If <unwanted condition>, then the <system> shall <response>".
- **Constraint vs preference:** "must run in the EU" is not negotiable; "prefer Postgres" is.
- **Non-goals:** things a reasonable reader might expect that you are deliberately not doing.
- **Design doc vs ADR:** the design doc explores and proposes; an ADR records one decision that was made ([[architecture-decision-records]]).

## When to use / scenarios
- Several teams are affected, the work takes more than about two weeks, or the change is hard to undo (data model, public API, vendor, security boundary).
- Reviewers keep reopening the same argument in pull requests.
- Handing work to another team, a contractor or a coding agent.
- When NOT: the solution is obvious and easily reversed. Write the ticket and build it. If uncertainty is about feasibility, make a time-boxed prototype first and write afterwards.

## How it works / example
From request to requirement:

| Vague | Testable |
|---|---|
| "Search must be fast" | At 200 requests per second on 5 million products, p95 search latency shall be at most 300 ms, measured at the API |
| "Handle failures gracefully" | If the payment provider does not answer within 5 s, then the system shall keep the order as `pending` and retry for 24 h |
| "It should be secure" | The API shall return 404 to a user of tenant A for every object of tenant B, checked by an automated test on each route |
| "Support export" | When an admin requests an export of up to 1 million rows, the system shall email a link within 10 minutes that expires after 24 h |

Design doc skeleton:

```
Title, author, reviewers, status, date
1. Context and problem      facts, current numbers, why now
2. Goals and non-goals      measurable goals; explicit exclusions
3. Proposal                 overview, one diagram, data model, API, main flows
4. Alternatives             including "do nothing"; why each was rejected
5. Cross-cutting            security, privacy, failure modes, cost, observability
6. Rollout                  migration, flags, rollback, how success is measured
7. Open questions           with an owner and a date
```

Part of the review can be automated. A small check for requirements that cannot be tested:

```python
import re

VAGUE = r"\b(fast|quick(ly)?|scalable|user[- ]friendly|easy|robust|gracefully|flexible|efficient|secure|modern|etc|and/or|as needed|if possible)\b"

def review(req):
    issues = [f"vague: {m.group(0)}" for m in re.finditer(VAGUE, req, re.I)]
    if not re.search(r"\b(shall|must)\b", req, re.I):
        issues.append("no shall/must: obligation unclear")
    if re.search(r"\b(latency|throughput|available|availability|response time)\b", req, re.I) and not re.search(r"\d", req):
        issues.append("quality without a number")
    if len(re.findall(r"\b(?:shall|must)\b", req, re.I)) > 1:
        issues.append("several requirements in one")
    return issues

assert review("The search should be fast and scalable") == [
    "vague: fast", "vague: scalable", "no shall/must: obligation unclear"]
assert "quality without a number" in review("The API shall have high availability")
assert review("When a user submits an order twice with the same key, the system shall charge the card once.") == []
print("ok")
```

Review: send it to the few people who can say no, give a deadline, settle comments in the doc, hold one meeting only for what stays open, and record the decision. After launch, correct the doc or mark it superseded.

## Trade-offs
- **More detail vs speed:** detail pays off where a mistake is expensive. Specify interfaces, data and failure behaviour; leave internals to the implementer.
- **Written up front vs evolving:** fix the goals and constraints early, and let the solution change as you learn.
- **Broad vs narrow review:** many reviewers find more problems and cause delay and bikeshedding. Separate approvers from people who are informed.
- **Formal templates vs free form:** templates stop omissions, and also invite filler. Allow "not applicable, because...".

## Gotchas
- The solution disguised as a requirement ("we need Kafka"). Ask what would go wrong without it.
- Only the happy path: missing errors, empty states, permissions, concurrency, limits, data migration and deletion.
- No alternatives section usually means that the decision came before the document.
- A design doc that restates the implementation in prose, with no reasoning, has no value.
- Quality numbers copied from another system ("99.999%") without a cost or a user need ([[slis-slos-error-budgets]]).
- Agreement by silence: ask named people for an explicit yes.
- For coding agents, unstated conventions are invisible. Include commands, constraints and an acceptance check ([[ai-assisted-software-development]]).

## Related
- [[architecture-decision-records]] - recording the outcome.
- [[estimation-and-planning]] - sizing what was specified.
- [[documentation-practices]] - keeping it findable and current.
- [[tdd-and-bdd]] - turning criteria into executable checks.
- [[threat-modeling]] - the security section of a design.
- [[system-design-interview-framework]] - the same steps under time pressure.

## References
- Ubl, "Design Docs at Google" (2020).
- Mavin, "EARS: Easy Approach to Requirements Syntax".
- arc42 Quality Model; RFC 2119 (meaning of MUST, SHOULD, MAY).
- Wiegers and Beatty, *Software Requirements* (3rd ed.); Bass, Clements, Kazman, *Software Architecture in Practice*.
