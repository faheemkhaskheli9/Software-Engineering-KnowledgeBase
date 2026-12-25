---
title: Profiling and benchmarking
category: fundamentals
tags: [profiling, benchmarking, flame-graph, sampling, tracing, microbenchmark, performance, regression, use-method]
use_cases:
  - "read a flame graph and work out where the CPU time goes"
  - "profile a live production process without restarting or slowing it"
  - "prove that a change made the code faster and not just luckier"
  - "catch performance regressions in CI without constant false alarms"
  - "choose between a sampling profiler, a tracing profiler and distributed tracing"
status: draft
last_verified: 2026-12-25
applies_to: ["python >=3.10"]
sources:
  - https://queue.acm.org/detail.cfm?id=2927301
  - https://brendangregg.com/Slides/ACMApplicative2016_SystemMethodology.pdf
  - https://www.brendangregg.com/overview.html
  - https://docs.python.org/3.15/library/profiling.sampling.html
  - "Systems Performance (Brendan Gregg), 2nd ed., chapters 2, 6 and 12"
---

# Profiling and benchmarking

## Summary
A profiler answers "where does the time go?" and a benchmark answers "is this version faster?". They fail in opposite ways: profiles get misread, benchmarks get polluted by noise. Start with a sampling profiler on a realistic workload, read it as a flame graph, change one thing, and then compare repeated interleaved runs instead of two single timings. The reasons programs are slow are covered in [[memory-and-performance]]; this topic is about measuring them properly.

## Key concepts
- **Sampling profiler:** records the call stack many times a second. Low, fairly constant overhead, so it suits production. It can miss rare short calls, and it gives proportions, not call counts.
- **Tracing (deterministic) profiler:** records every call and return. Exact counts, but the overhead is large and falls mostly on small functions, which distorts the ranking.
- **On-CPU and off-CPU time:** a CPU profile shows computation. Waiting on locks, disks or the network needs a wall-clock or off-CPU profile.
- **Self time and cumulative time:** time in the function's own code, and time including everything it calls.
- **Flame graph:** each box is a function, width is its share of samples, and the y-axis is stack depth. The x-axis is *not* time: siblings are sorted so equal stacks merge. Look for wide boxes at the leaf edge.
- **Differential flame graph:** colours show what grew or shrank between two profiles.
- **USE method:** for every resource check utilisation, saturation and errors, before going into code.
- **Microbenchmark:** times one small operation. Dead-code elimination, warm caches and constant inputs make it easy to measure nothing.
- **Noise:** frequency scaling, neighbours, garbage collection and memory layout. Use many runs and show the spread.
- **Coordinated omission:** a load generator that waits for each slow reply before sending the next hides the queueing users would see ([[performance-and-load-testing]]).

## When to use / scenarios
- **A service uses too much CPU:** attach a sampling profiler to the live process for a short window under real traffic.
- **A request is slow but the CPU is idle:** use a distributed trace or wall-clock profile first; a CPU profile will be nearly empty ([[observability-logs-metrics-traces]]).
- **Memory growth:** compare allocation snapshots instead of CPU samples.
- **Choosing between two implementations:** a microbenchmark with realistic sizes, then confirm in the whole program.
- **Fleet-wide cost work:** continuous profiling, which samples every host all the time and shows the most expensive functions overall.
- **When NOT to:** do not microbenchmark code that takes 1% of the request, and do not optimise before a profile. By Amdahl's law the best possible gain is the part you are touching.

## How it works / example
```
symptom -> USE check on CPU, memory, disk, network
        -> CPU busy?  sampling profile -> flame graph -> widest leaf boxes
        -> CPU idle?  trace / off-CPU   -> locks, I/O, downstream calls
        -> hypothesis -> one change -> A/B benchmark -> keep or revert
```

A minimal sampling profiler shows how folded stacks, the input format of flame graphs, are produced:

```python
import collections, sys, threading, time

def sample(target_id, stop, out, interval=0.002):
    while not stop.is_set():
        frame, stack = sys._current_frames().get(target_id), []
        while frame:
            stack.append(frame.f_code.co_name)
            frame = frame.f_back
        out[";".join(reversed(stack))] += 1
        time.sleep(interval)

def cheap():
    return sum(i for i in range(2_000))

def costly():
    return sum(i * i for i in range(60_000))

def handler(until):
    while time.perf_counter() < until:
        cheap()
        costly()

stacks, stop = collections.Counter(), threading.Event()
t = threading.Thread(target=sample, args=(threading.get_ident(), stop, stacks))
t.start()
handler(time.perf_counter() + 0.6)
stop.set(); t.join()

inside = collections.Counter()
for stack, n in stacks.items():
    for fn in set(stack.split(";")):
        inside[fn] += n                         # cumulative: function anywhere on the stack
print(inside.most_common(4))
assert inside["costly"] > inside["cheap"]
```

Comparing two versions: interleave the runs so drift hits both, and use a permutation test instead of trusting one number.

```python
import random, statistics, time

def concat(n):
    s = ""
    for i in range(n):
        s = s + str(i) + ","
    return s

def joined(n):
    return "".join(f"{i}," for i in range(n))

def once(fn):
    t = time.perf_counter()
    for _ in range(20):
        fn(400)
    return time.perf_counter() - t

assert concat(50) == joined(50)                 # same behaviour first, then speed
a, b = [], []
for _ in range(40):
    pair = [(concat, a), (joined, b)]
    random.shuffle(pair)                        # order must not favour one side
    for fn, out in pair:
        out.append(once(fn))

def p_value(a, b, rounds=2_000):
    seen, pool, hits = abs(statistics.median(a) - statistics.median(b)), a + b, 0
    for _ in range(rounds):
        random.shuffle(pool)
        diff = abs(statistics.median(pool[:len(a)]) - statistics.median(pool[len(a):]))
        hits += diff >= seen
    return hits / rounds

print(f"ratio {statistics.median(b) / statistics.median(a):.2f}, p={p_value(a, b):.3f}")
same = [1.0 + (i % 7) / 100 for i in range(40)]
assert p_value(same, same[::-1]) > 0.05         # identical samples: no false win
```

On Python 3.15 and later the standard library has a sampling profiler that can also attach to a running process:

```sh
python -m profiling.sampling run --flamegraph -o out.html app.py
python -m profiling.sampling attach <pid>
```

**In CI:** shared runners are noisy. Prefer counts that do not vary (queries per request, allocations, instructions), run old and new code in the same job, and fail only on a change larger than the noise you have measured.

## Trade-offs
- **Sampling or tracing:** low overhead and honest proportions, against exact counts. Start with sampling.
- **Production or laboratory:** production has the real data shapes and contention; a laboratory gives repeatability. Find in production, verify in the lab.
- **Minimum or median time:** the minimum approximates the code's cost without interference; the median, with a spread, is closer to what users get.
- **Continuous profiling:** answers "what changed since Tuesday?", for the price of storage and an agent on every host.

## Gotchas
- Reading a flame graph left to right as a timeline. It is not one; use a trace viewer for order in time.
- Profiling a debug build, an empty database or a cold JIT.
- Broken stacks: missing symbols or frame pointers give flat graphs full of unknown frames.
- Benchmarking with sorted or repeated input lets branch prediction and caches flatter the code ([[cpu-caches-and-memory-hierarchy]]).
- Averages of percentiles are meaningless. Merge histograms instead.
- Attaching to a process usually needs elevated rights such as ptrace. Treat that access as sensitive, since it exposes memory.
- Optimising a wide box that is really a busy-wait or idle loop.

## Related
- [[memory-and-performance]] - typical causes and fixes once the hot spot is known
- [[performance-and-load-testing]] - whole-system tests under load
- [[observability-logs-metrics-traces]] - finding which service to profile
- [[cpu-caches-and-memory-hierarchy]] - why equal-looking code runs at different speeds
- [[ab-testing-and-experimentation]] - the same statistics applied to products

## References
- Brendan Gregg, The Flame Graph, ACM Queue: https://queue.acm.org/detail.cfm?id=2927301
- Brendan Gregg, System Methodology (USE method): https://brendangregg.com/Slides/ACMApplicative2016_SystemMethodology.pdf
- Python `profiling.sampling`: https://docs.python.org/3.15/library/profiling.sampling.html
- Brendan Gregg, *Systems Performance*, 2nd ed.
