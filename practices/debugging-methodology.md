---
title: Systematic debugging
category: practices
tags: [debugging, root-cause, git-bisect, delta-debugging, reproduction, troubleshooting, heisenbug, hypothesis, logging, minimal-example]
use_cases:
  - "a bug appeared somewhere in the last few hundred commits and I need to find which one"
  - "a failure happens only in production and I cannot reproduce it locally"
  - "stop changing things at random and find the real cause"
  - "give an AI coding agent a procedure for fixing a bug properly"
status: stable
last_verified: 2026-12-24
sources:
  - https://git-scm.com/docs/git-bisect
  - https://sre.google/sre-book/effective-troubleshooting/
  - https://www.debuggingbook.org/html/DeltaDebugger.html
  - "Why Programs Fail: A Guide to Systematic Debugging, Andreas Zeller, 2nd ed., 2009"
  - "Debugging: The 9 Indispensable Rules, David J. Agans, 2002"
---

# Systematic debugging

## Summary
Debugging is a search for the first place where the program's actual state differs from the expected one. The quick way is methodical: get a reliable reproduction, narrow the search space by halves, test one hypothesis at a time, and confirm the cause by making the failure appear and disappear on demand. The fix comes last, together with a test that failed before it.

## Key concepts
- **Defect, infection, failure:** wrong code creates wrong state, which spreads until someone sees it. The visible error is often far from the cause.
- **Reproduction:** exact input, version, configuration and environment that trigger the failure. Without one you cannot prove a fix.
- **Hypothesis:** a statement that predicts something you can observe. "It is the cache" is vague; "with the cache off, the wrong total disappears" is testable.
- **Bisection:** cut the space in half each step: commits, input, configuration, code path. About 10 steps cover 1000 candidates.
- **Delta debugging:** automatic shrinking of a failing input to a minimal one.
- **Root cause vs trigger:** the trigger set it off today; the root cause made it possible.
- **Heisenbug:** changes or vanishes when observed, typically a race, uninitialised state or timing.

## When to use / scenarios
- Any bug not explained by the first look at the error message and the stack trace.
- A regression between two known versions: bisect commits.
- "Works on my machine": compare versions, configuration, data, time zone, locale, resources and permissions.
- During an outage, **mitigate first** (roll back, disable the flag, fail over) while keeping evidence, and find the cause afterwards ([[incident-response-and-postmortems]]).
- When NOT: do not spend a day on a cosmetic one-off. Record what is known and move on.

## How it works / example
The loop:

1. **Read** the whole error, including the first exception in the chain, and the logs just before it.
2. **Reproduce**, then automate it as one command or a failing test.
3. **Minimise** input and environment.
4. **Locate:** what changed? Where along the data's path is the value last right and first wrong?
5. **Hypothesise, predict, test.** Change one thing. Write down the result. Revert what did not help.
6. **Prove it:** the failure goes away with the fix and comes back without it.
7. **Fix the cause**, add the regression test, and look for the same mistake elsewhere.

Bisecting history, with a script that exits 0 for good, 1 for bad and 125 for "cannot test this commit":

```
git bisect start HEAD v2.3.0                # bad, then good
git bisect run ~/repro.sh                   # keep it outside the repo: old commits do not contain it
git bisect reset
```

Shrinking a failing input automatically (a simple form of delta debugging):

```python
def minimise(items, fails):
    """Smallest subset found that still fails; removing any single element makes it pass."""
    assert fails(items), "input must fail to begin with"
    chunk = max(len(items) // 2, 1)
    while True:
        i, shrunk = 0, False
        while i < len(items):
            candidate = items[:i] + items[i + chunk:]
            if candidate and fails(candidate):
                items, shrunk = candidate, True      # still fails without this chunk: drop it
            else:
                i += chunk
        if chunk > 1:
            chunk //= 2
        elif not shrunk:
            return items

calls = 0
def import_fails(rows):
    """Stand-in for the real program: breaks when a refund precedes its order."""
    global calls
    calls += 1
    seen = set()
    for kind, order in rows:
        if kind == "order":
            seen.add(order)
        elif order not in seen:
            return True
    return False

rows = [("order", n) for n in range(500)]
rows.insert(120, ("refund", 700))
rows.append(("order", 700))
small = minimise(rows, import_fails)
print(small, "after", calls, "runs")
assert small == [("refund", 700)]                    # 502 rows down to the one that matters
assert calls < 60
```

For intermittent bugs, first measure the rate (fails 3 in 200 runs), then try to raise it: loop, load, fewer CPUs, inserted delays. You need the rate to know whether a fix worked. If the failure rate is `p`, the chance of `n` clean runs by luck is `(1 - p)^n`; at 1.5% that takes about 200 clean runs to fall to 5%.

## Trade-offs
- **Debugger vs logging:** a debugger suits local, deterministic problems; logs and traces suit production, concurrency and anything timing-sensitive, because pausing hides the bug.
- **Reproduce locally vs observe in production:** local is quicker to iterate. When data or load is the cause, add targeted telemetry in production instead of guessing ([[observability-logs-metrics-traces]]).
- **Quick patch vs root cause:** patch to stop the damage and say that it is a patch. An unexplained fix usually returns.
- **Rewrite vs understand:** rewriting code you do not understand also removes the knowledge of why it failed.

## Gotchas
- Changing several things at once: it works now, and you do not know why.
- Assuming instead of checking: is this the right server, build, branch, database? Prove that your change is running by breaking it on purpose.
- Catching the exception or adding a null check where it surfaced hides the infection upstream.
- "It went away" without an explanation means it is still there.
- `git bisect` on a flaky check gives a confident wrong answer. Make the script repeat the test enough times to be reliable.
- Blaming the compiler, library or network first. It happens; your most recent change is far more likely.
- Correlation in time with a deploy is a lead, not proof.
- For AI coding agents: require the failing test before the fix, and reject a fix that edits the test or silences the error ([[ai-assisted-software-development]]).

## Related
- [[observability-logs-metrics-traces]] - evidence from running systems.
- [[incident-response-and-postmortems]] - when the bug is an outage.
- [[flaky-tests]] - intermittent failures in the test suite.
- [[error-handling-strategies]] - errors that carry enough context to debug.
- [[git-workflows-and-branching]] - small commits make bisecting useful.
- [[property-based-and-fuzz-testing]] - tools that find and shrink failing inputs.

## References
- Zeller, *Why Programs Fail* (2nd ed., 2009) and *The Debugging Book*, "Reducing Failure-Inducing Inputs".
- Agans, *Debugging: The 9 Indispensable Rules* (2002).
- Google, *Site Reliability Engineering*, ch. 12 "Effective Troubleshooting".
- Git documentation, `git-bisect`.
