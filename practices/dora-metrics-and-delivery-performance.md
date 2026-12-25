---
title: DORA metrics and delivery performance
category: practices
tags: [dora, metrics, lead-time, deployment-frequency, change-failure-rate, delivery-performance, productivity]
use_cases:
  - "measure whether our delivery process is getting better"
  - "management wants a developer productivity metric"
  - "calculate lead time and change failure rate from git and deploy data"
  - "find out why finished code waits weeks before release"
status: draft
last_verified: 2026-12-25
sources:
  - https://dora.dev/guides/dora-metrics/
  - https://dora.dev/guides/dora-metrics/history/
  - "Accelerate (Forsgren, Humble, Kim), 2018"
---

# DORA metrics and delivery performance

## Summary
The DORA research programme measures software delivery with five numbers: three for throughput (change lead time, deployment frequency, failed deployment recovery time) and two for instability (change fail rate, deployment rework rate). Use them to compare one service with its own past and to find the slowest step. Do not use them to rank people or unlike teams. The numbers show that something is slow or fragile; conversations and value-stream mapping show why.

## Key concepts
- **Change lead time:** from commit to running in production. It covers review, build, test and release waiting, not the time an idea spent in a backlog.
- **Deployment frequency:** how often a service is deployed to production.
- **Failed deployment recovery time:** how long it takes to recover from a deployment that needed immediate intervention. It replaced the older "time to restore service", which mixed in outages that no deployment caused.
- **Change fail rate:** the share of deployments that needed immediate intervention, such as a rollback or hotfix.
- **Deployment rework rate:** the share of deployments that were unplanned and made because of an incident in production. Added in 2024.
- **Speed and stability go together.** The research finds that good teams tend to do well on both. Small changes are quicker to review, easier to test and simpler to undo.
- **Leading and lagging:** these are outcomes. Batch size, review waiting time and pipeline duration are what a team can change this week.
- **Goodhart's law:** a measure that becomes a target stops measuring well.

## When to use / scenarios
- **Before and after a change in process:** trunk-based work, a faster pipeline, an internal platform. Take the baseline first.
- **Explaining investment:** "lead time is nine days, of which seven are waiting for a release window" is a clear case for automation.
- **One service or application at a time,** where team, code and pipeline are the same.
- **When NOT to:** for individual reviews, bonuses or league tables. Also when a team deploys a few times a year (firmware, store-reviewed apps): the counts are too small, so look at each release. They say nothing about whether you build the right thing; pair them with product measures ([[ab-testing-and-experimentation]]).

## How it works / example
```
commit --> review --> merge --> build + test --> wait for release --> deploy --> healthy?
|<---------------- change lead time ------------------------------------->|      |
                                                       failed: intervention <-----+
                                                       |<-- recovery time -->|
```

Two event streams are enough: deployments with the commits they contain, and the interventions linked to them.

```python
from datetime import datetime as dt, timedelta
from statistics import median

def t(day, hour=9):
    return dt(2026, 11, day, hour)

deploys = [  # commits: list of commit times included for the first time in this deploy
    {"id": 1, "at": t(3), "commits": [t(1), t(2)], "unplanned": False},
    {"id": 2, "at": t(5), "commits": [t(4)], "unplanned": False},
    {"id": 3, "at": t(5, 11), "commits": [t(5, 10)], "unplanned": True},     # hotfix for 2
    {"id": 4, "at": t(12), "commits": [t(6), t(6), t(9)], "unplanned": False},
    {"id": 5, "at": t(17), "commits": [t(16)], "unplanned": False},
]
failed = {2: t(5, 11)}       # deploy id -> time service was healthy again

def dora(deploys, failed, days):
    lead = [d["at"] - c for d in deploys for c in d["commits"]]
    recovery = [failed[d["id"]] - d["at"] for d in deploys if d["id"] in failed]
    return {
        "lead_time_median": median(lead),
        "deploys_per_week": len(deploys) / days * 7,
        "change_fail_rate": len(failed) / len(deploys),
        "rework_rate": sum(d["unplanned"] for d in deploys) / len(deploys),
        "recovery_median": median(recovery) if recovery else None,
    }

m = dora(deploys, failed, days=28)
for name, value in m.items():
    print(f"{name:18} {value}")
assert m["lead_time_median"] == timedelta(days=1, hours=12)
assert m["change_fail_rate"] == 0.2 and m["rework_rate"] == 0.2
assert m["recovery_median"] == timedelta(hours=2)

# where does the time go? stages of one change, in hours
stages = {"coding to review": 3, "waiting for review": 30, "review": 2,
          "pipeline": 1, "waiting for release": 120}
worst = max(stages, key=stages.get)
print("start with:", worst, f"{stages[worst] / sum(stages.values()):.0%} of lead time")
assert worst == "waiting for release"
```

**Using them:**
1. Write the definitions down: what counts as a deployment, which commit time you use, and what an "intervention" is. Keep them stable.
2. Collect automatically from the repository, the pipeline and the incident tool.
3. Show medians and a high percentile over some weeks. Averages hide the one change that took a month.
4. Pick one constraint, run one experiment, and look again after a few weeks.

**What usually helps:** smaller pull requests ([[code-review]]), short-lived branches, a faster and trustworthy test suite ([[flaky-tests]]), automated deployment with canaries, and flags that separate deploy from release ([[feature-flags]]).

## Trade-offs
- **Automatic data or surveys:** system data is objective and misses frustration, waiting on people and unclear requirements. A short regular survey covers those.
- **Benchmarks:** published clusters are motivating, but they come from survey answers and change each year. Your own trend is safer evidence.
- **Few or many metrics:** five numbers cannot describe all of engineering. The SPACE framework adds satisfaction and collaboration, at the price of more collection work.

## Gotchas
- Deploying empty changes, or splitting one deployment into ten, to improve frequency.
- Blame for failures leads to unreported failures and an excellent change fail rate.
- Averaging across the organisation: one busy service hides twenty stuck ones.
- Squash merges and rebases rewrite commit times, so lead time looks shorter. Take the first commit time from the pull request.
- Counting deployments to staging, or counting one release to forty servers as forty.
- Reading a rise in change fail rate as decline when detection just became better.
- Buying a dashboard and changing nothing. The review meeting matters more than the chart.

## Related
- [[ci-cd-pipelines]] - the usual place to win lead time
- [[deployment-strategies]] - lowering the cost of a failed change
- [[agile-scrum-kanban]] - flow and work-in-progress limits
- [[platform-engineering-and-developer-platforms]] - improving delivery for many teams at once
- [[incident-response-and-postmortems]] - the source of recovery data

## References
- DORA, Software delivery performance metrics: https://dora.dev/guides/dora-metrics/
- DORA, A history of the metrics: https://dora.dev/guides/dora-metrics/history/
- Forsgren, Humble and Kim, *Accelerate* (2018)
