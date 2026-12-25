---
title: On-call and alerting
category: reliability
tags: [on-call, alerting, paging, burn-rate, alert-fatigue, runbook, escalation, rotation, slo]
use_cases:
  - "the on-call engineer gets forty pages a night and ignores most of them"
  - "decide which conditions should wake someone and which can wait for a ticket"
  - "set up burn-rate alerts from an SLO instead of CPU thresholds"
  - "start a fair on-call rotation for a small team"
  - "write a runbook someone half asleep can follow"
status: draft
last_verified: 2026-12-25
sources:
  - https://sre.google/workbook/alerting-on-slos/
  - https://sre.google/sre-book/being-on-call/
  - https://sre.google/workbook/on-call/
  - https://sre.google/sre-book/monitoring-distributed-systems/
  - https://cloud.google.com/blog/topics/developers-practitioners/why-focus-symptoms-not-causes
  - https://developers.soundcloud.com/blog/alerting-on-slos
---

# On-call and alerting

## Summary
A page is a claim that a human must act now. Every page that does not meet that bar teaches people to ignore the next one. Alert on symptoms users feel, measured against an SLO and its error budget, send slower problems to a ticket queue, and treat the on-call load itself as a number to be kept low. What to do once an incident is declared is covered in [[incident-response-and-postmortems]]; this topic is about deciding when to call someone, and making that role sustainable.

## Key concepts
- **Page, ticket, log:** act now; act within days; keep for diagnosis. If an alert fits none of these, delete it.
- **Symptom and cause:** "checkout fails for 3% of users" is a symptom; "CPU at 90%" is a possible cause. Page on symptoms, and show causes on the dashboard the page links to.
- **Burn rate:** how fast the error budget is being spent. At 1, a 30-day budget lasts exactly 30 days; at 14.4, one hour uses 2% of it.
- **Multi-window alert:** both a long and a short window must exceed the threshold. The long one gives confidence, the short one makes the alert stop soon after recovery. Google's workbook suggests a short window one twelfth of the long one.
- **Precision and recall:** the share of alerts that were real, and the share of real problems that alerted.
- **Alert fatigue:** repeated false or useless pages lead to slower or missing responses.
- **Primary, secondary, escalation:** who is called first, who next, and after how many minutes without acknowledgement.
- **Runbook:** the steps for this alert: what it means, how to check, how to mitigate, whom to call.
- **Operational load:** Google's SRE book aims for at most two incidents per 12-hour shift, so each can be handled and followed up properly.

## When to use / scenarios
- **User-facing service with an SLO:** page on fast burn, open a ticket on slow burn ([[slis-slos-error-budgets]]).
- **Low traffic:** one failure among ten requests looks like 10% errors. Add synthetic requests, require a minimum count, or use longer windows.
- **Batch jobs:** alert on age of the last success against a deadline, not on each failed attempt.
- **Hard limits that approach slowly** (disk, certificates, quotas): tickets with days of notice, and a page only when hours remain.
- **When NOT to page:** automation already fixed it, nobody can do anything before morning, or the same fault has paged through another alert. A small internal tool may need business-hours cover only.

## How it works / example
Starting points from the Google SRE workbook, for a 30-day SLO:

| Budget spent | Long window | Short window | Burn rate | Action |
|---|---|---|---|---|
| 2% | 1 h | 5 min | 14.4 | page |
| 5% | 6 h | 30 min | 6 | page |
| 10% | 3 days | 6 h | 1 | ticket |

```
metrics -> SLI (good / total) -> burn rate over windows --> page: primary -> secondary -> lead
                                                        \-> ticket queue
page contains: what users see | since when | dashboard | runbook | recent deploys
```

The evaluation is a few lines, and testing it against made-up outages shows what the second window buys:

```python
RULES = [("page", 60, 5, 14.4), ("page", 360, 30, 6.0), ("ticket", 4320, 360, 1.0)]

def burn(errors, minute, window, budget):
    """errors[i] is the error ratio in minute i; steady traffic assumed."""
    part = errors[max(0, minute - window + 1): minute + 1]
    return sum(part) / window / budget

def evaluate(errors, minute, slo=0.999):
    budget = 1 - slo
    for action, long_, short, limit in RULES:
        if burn(errors, minute, long_, budget) >= limit and \
           burn(errors, minute, short, budget) >= limit:
            return action
    return None

def simulate(ratio, start, length, total=4320):
    errors = [ratio if start <= m < start + length else 0.0 for m in range(total)]
    fired = {}
    for m in range(total):
        action = evaluate(errors, m)
        if action:
            fired.setdefault(action, []).append(m - start)
    return fired

assert round(14.4 * 1 / (30 * 24), 3) == 0.02             # 1 h at 14.4 spends 2% of 30 days

outage = simulate(1.0, 1000, 60)                          # everything fails for an hour
print("full outage pages after", outage["page"][0] + 1, "min")
assert outage["page"][0] + 1 <= 2

leak = simulate(0.02, 1000, 300)                          # 2% errors
print("2% errors page after", leak["page"][0] + 1, "min")
assert 40 <= leak["page"][0] + 1 <= 50

blip = simulate(0.05, 1000, 5)                            # five bad minutes
assert "page" not in blip                                 # nobody is woken for it

def long_window_only(errors, m):
    return burn(errors, m, 60, 0.001) >= 14.4
errors = [1.0 if 1000 <= m < 1010 else 0.0 for m in range(1200)]
single = [m for m in range(1200) if long_window_only(errors, m)]
both = [m for m in range(1200) if evaluate(errors, m) == "page" and burn(errors, m, 5, 0.001) >= 14.4]
print("still firing after recovery:", single[-1] - 1009, "min vs", both[-1] - 1009, "min")
assert single[-1] - 1009 > 5 * (both[-1] - 1009)
```

**Runbook skeleton:** meaning and user impact; first check with a link and the expected value; safe mitigation (roll back, switch the flag, add capacity) with exact commands; how to confirm recovery; when and whom to escalate to; date last tested.

**Healthy rotation:** enough people that nobody is on call back to back; a secondary; a written handover; paid or returned time; the right to hand over after a bad night; new members shadow first. Review every page weekly with one question: did a human have to act, and could the system have done it instead?

## Trade-offs
- **Sensitive or quiet:** lower thresholds find problems sooner and wake people for noise. Two burn rates cover fast and slow failures better than one threshold ever can.
- **You build it, you run it, or a separate operations team:** ownership gives fast fixes and an incentive to remove noise; small teams may not have the people for a 24-hour rotation.
- **Follow-the-sun:** nobody is woken, but it needs staff in several time zones and careful handovers.
- **Automatic remediation:** removes toil and can hide a worsening fault. Count how often it runs, and open a ticket when it rises.

## Gotchas
- Alerting on every microservice's error rate. One failing dependency becomes thirty pages; group them and page at the user-facing edge.
- No alert when metrics stop arriving. A dead exporter looks like a perfect service.
- The alerting path runs on the system it watches. Send an external heartbeat that pages when it goes silent.
- Alerts copied from a template with thresholds nobody can explain.
- Muting without an expiry date.
- Runbooks that say "investigate". Give the first command.
- Counting heroic nights as success. Load that stays above target is a signal to stop feature work ([[technical-debt-management]]).

## Related
- [[slis-slos-error-budgets]] - where the targets and budgets come from
- [[incident-response-and-postmortems]] - roles and steps after the page
- [[observability-logs-metrics-traces]] - the data to diagnose with
- [[health-checks-and-graceful-shutdown]] - failures that should heal without a human
- [[chaos-engineering]] - testing that alerts fire before a real outage

## References
- Google SRE Workbook, Alerting on SLOs: https://sre.google/workbook/alerting-on-slos/
- Google SRE Book, Being On-Call: https://sre.google/sre-book/being-on-call/
- Google SRE Workbook, On-Call: https://sre.google/workbook/on-call/
- Google SRE Book, Monitoring Distributed Systems: https://sre.google/sre-book/monitoring-distributed-systems/
- SoundCloud, Alerting on SLOs like pros: https://developers.soundcloud.com/blog/alerting-on-slos
