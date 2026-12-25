---
title: Team topologies and Conway's law
category: practices
tags: [team-topologies, conways-law, organisation, ownership, cognitive-load, platform-team, team-boundaries]
use_cases:
  - "every feature needs four teams and three meetings to ship"
  - "decide how to split teams as engineering grows from 10 to 50 people"
  - "our microservices are coupled because the teams are"
  - "find out what a platform team should and should not do"
status: draft
last_verified: 2026-12-25
sources:
  - https://martinfowler.com/bliki/TeamTopologies.html
  - https://teamtopologies.com/key-concepts
  - https://www.martinfowler.com/bliki/ConwaysLaw.html
  - https://thoughtworks.com/en-au/radar/techniques/inverse-conway-maneuver
  - "Team Topologies (Matthew Skelton, Manuel Pais), 2019"
---

# Team topologies and Conway's law

## Summary
Conway's law says that a system's structure ends up copying the communication structure of the organisation that builds it. So drawing service boundaries without looking at teams rarely works. Organise most teams around a stream of business change that they can deliver end to end, keep what each must know small enough to handle, and support them with a few platform, enabling and specialist teams. Decide on purpose how teams interact, and for how long.

## Key concepts
- **Conway's law** (Melvin Conway, 1968): three teams building a compiler tend to produce a three-pass compiler. It is an observed tendency, not a mathematical rule.
- **Inverse Conway manoeuvre:** shape teams to match the architecture you want, so that the pull of the law works for you.
- **Four team types** (Skelton and Pais):
  - **Stream-aligned:** owns a product area or user journey from idea to operation. Most teams should be this type.
  - **Platform:** offers internal services that stream-aligned teams use without waiting for a person.
  - **Enabling:** specialists who teach a skill for a limited time, then leave.
  - **Complicated-subsystem:** owns a part that needs rare expertise, such as a codec or a pricing engine.
- **Three interaction modes:** *collaboration* (working closely, for discovery), *X-as-a-Service* (using something with little contact), *facilitating* (helping another team to learn).
- **Cognitive load:** everything a team must keep in mind: domain, code, tools, operations. Beyond a limit, quality and speed fall.
- **Team API:** what others need in order to work with a team: what it owns, its interfaces, how to ask, and response times.

## When to use / scenarios
- **Many cross-team tickets for one feature:** the boundaries cut across the flow of change. Redraw them around it.
- **Splitting a monolith:** decide team ownership together with module boundaries ([[domain-driven-design]], [[migrating-monolith-to-services]]).
- **Growing past one team:** split by user journey or business capability before splitting by technical layer.
- **Starting a platform:** begin with what several teams already build again and again ([[platform-engineering-and-developer-platforms]]).
- **When NOT to:** with one or two teams, direct talk works and formal types add nothing. A reorganisation costs months of reduced output and trust, so do not use one to solve a problem that a clear interface or a named owner would fix.

## How it works / example
```
 layer teams:   UI team <-> API team <-> DB team        every feature crosses all three
 stream teams:  [ checkout ] [ catalogue ] [ delivery ]  a feature stays inside one
                      \           |            /
                       +---- platform team ----+         used as a service
                enabling team: visits checkout for six weeks to teach load testing
```

Version control already knows how well boundaries fit. Count how often one change needs more than one team, and find which pairs move together:

```python
from collections import Counter
from itertools import combinations

owners = {"checkout/": "checkout", "catalogue/": "catalogue",
          "delivery/": "delivery", "pricing/": "catalogue"}

changes = [  # files touched by each merged feature
    ["checkout/cart.py", "pricing/discount.py"],
    ["checkout/pay.py"],
    ["pricing/discount.py", "checkout/cart.py", "checkout/total.py"],
    ["catalogue/search.py"],
    ["delivery/slots.py"],
    ["pricing/rules.py", "checkout/cart.py"],
]

def team_of(path, owners):
    return next(team for prefix, team in owners.items() if path.startswith(prefix))

def coupling(changes, owners):
    pairs, crossing = Counter(), 0
    for files in changes:
        teams = sorted({team_of(f, owners) for f in files})
        crossing += len(teams) > 1
        pairs.update(combinations(teams, 2))
    return crossing / len(changes), pairs

before, pairs = coupling(changes, owners)
print(f"{before:.0%} of changes need several teams; worst pair {pairs.most_common(1)}")
assert before == 0.5 and pairs[("catalogue", "checkout")] == 3

after, _ = coupling(changes, {**owners, "pricing/": "checkout"})   # move one module
print(f"after moving pricing to checkout: {after:.0%}")
assert after == 0
```

A module that always changes with another team's code sits with the wrong owner, or the interface between them is missing. Check the result against domain knowledge before you move anything: a few months of history can reflect a single project.

**A light process:**
1. List the main streams of change and which teams each one needs today.
2. Ask each team what it owns and what it would gladly give up. This is a usable proxy for cognitive load.
3. Name the type of each team, and the mode and end date of each important interaction.
4. Change one boundary, move the code, pipelines, alerts and on-call duty with it, and look again after a quarter.

## Trade-offs
- **Stream-aligned or functional teams:** the first ships without handovers; the second deepens skills and shares specialists. Guilds or communities of practice recover some of the depth.
- **Autonomy or duplication:** independent teams will solve the same problem twice. Accept it for small things, and extract a platform service when the pattern has settled.
- **Stable teams or project teams:** long-lived teams keep knowledge and ownership; project teams move people to priorities and leave orphaned systems.
- **Collaboration or service:** close work finds the right interface faster and costs both teams focus. Time-box it.

## Gotchas
- Renaming the operations team "platform" while it still works through tickets.
- One team per microservice, or five services for each engineer. Size ownership by team capacity.
- An architecture group that designs boundaries with no power over teams, so the law undoes its work.
- Shared ownership of a service between two teams, which means nobody owns it at three in the morning.
- Splitting teams by location or company while their modules need daily contact.
- Enabling teams that become a permanent dependency.
- Moving people and leaving the repositories, dashboards and alerts with the old team.

## Related
- [[monolith-vs-microservices]] - service boundaries need matching teams
- [[domain-driven-design]] - bounded contexts as candidate team boundaries
- [[platform-engineering-and-developer-platforms]] - the platform team type in detail
- [[data-mesh]] - the same idea applied to analytical data
- [[coupling-cohesion-and-design-principles]] - the code-level counterpart

## References
- Martin Fowler, Team Topologies: https://martinfowler.com/bliki/TeamTopologies.html
- Team Topologies, Key concepts: https://teamtopologies.com/key-concepts
- Martin Fowler, Conway's Law: https://www.martinfowler.com/bliki/ConwaysLaw.html
- Skelton and Pais, *Team Topologies* (2019)
