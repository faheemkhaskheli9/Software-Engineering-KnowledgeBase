---
title: Design an online judge (running untrusted code)
category: case-studies
tags: [online-judge, sandbox, untrusted-code, isolate, gvisor, queue, contest, code-execution, case-study]
use_cases:
  - "practice the LeetCode or Codeforces system design interview question"
  - "run code submitted by users without risking our servers"
  - "add a code playground or notebook execution to our product"
  - "handle a burst of submissions at the start and end of a contest"
status: draft
last_verified: 2026-12-25
sources:
  - https://github.com/ioi/isolate
  - https://www.ucw.cz/isolate/isolate.1.html
  - https://gvisor.dev/docs/architecture_guide/intro/
---

# Design an online judge (running untrusted code)

## Summary
An online judge accepts source code, compiles it, runs it against hidden tests under time and memory limits, and reports a verdict. The product is simple; the hard parts are running hostile code safely, giving fair and repeatable timings, and absorbing contest bursts. Put submissions in a durable queue, run them on disposable workers in a separate network with no credentials, and isolate every run with a sandbox. The same design serves code playgrounds, CI runners and tools that execute generated code.

## Key concepts
- **Verdicts:** accepted, wrong answer, time limit, memory limit, output limit, runtime error, compile error, and **internal error**, which is never the user's fault and must be retried.
- **CPU time and wall time:** limit both. CPU time judges the algorithm, wall time stops a program that sleeps.
- **Sandbox layers:** an unprivileged user, namespaces (own view of files, processes and network), cgroups (memory, CPU and process limits), system-call filtering, and a read-only file system.
- **`isolate`:** the sandbox written for the International Olympiad in Informatics. Each box gets its own user ID, and control groups account for all processes of the program together.
- **User-space kernel or microVM:** gVisor intercepts system calls in an application kernel; a microVM gives each run its own guest kernel. Both put another barrier in front of the host kernel, which containers share ([[containers-and-docker]]).
- **Checker:** a program that decides if output is right when many answers are valid. **Interactor:** talks to the solution while it runs.
- **Rejudge:** running stored submissions again after a test was corrected.

## When to use / scenarios
Contests, courses, interviews, playgrounds, plug-in systems and agents that run code they wrote.
**When NOT to:** if users only need a fixed set of operations, offer configuration or a small expression language instead of general code. For browser-only exercises without secrets, run the code on the user's own machine through [[webassembly]] or a worker; hidden tests are then impossible, but so is an attack on your servers.

## How it works / example

### 1. Requirements
**Functional:** submit code in several languages; per-test verdicts; custom input; contests with a live scoreboard; rejudging; problem versions.
**Non-functional:** no escape from the sandbox, and no leak of tests or other people's code; a verdict within seconds; the same code gives the same verdict; no submission lost; fair queueing.

### 2. Estimation (assumptions)
- A contest with 20,000 people who submit 10 times in 2 hours: 28 per second on average. Take 10 times that at the peak: 280 per second.
- Each submission runs 30 tests of 0.2 s plus 2 s to compile: 8 CPU seconds.
- Peak need: 280 x 8 = 2,240 cores; average 224. Hence a queue, automatic scaling, and stopping at the first failed test where rules allow it.

### 3. API and data model
```
POST /submissions {problem_id, language, source}   Idempotency-Key -> 202 {id}
GET  /submissions/{id}      or server-sent events: queued -> compiling -> test 7/30 -> verdict

problem_version (problem_id, version, limits, checker, tests_ref)
submission      (id, user_id, problem_id, version, language, source_ref, created_at, status)
run             (submission_id, attempt, worker, image_digest, verdict, per_test[])
```
Store the problem version and the toolchain image digest with every run. Without them a verdict cannot be explained later.

### 4. Architecture
```
 web/API -> submissions DB + outbox -> queue (contest | practice | rejudge)
                                              |  leased jobs
   ------------------ separate account / network, no route to anything ------------------
                                       judge host (disposable)
                                         agent -> compile in box -> run each test in box
   ----------------------------------------------------------------------------------------
                                              |  signed result
 scoreboard <- result handler (idempotent) <--+
```
- The agent holds the only credential, limited to "take a job, post its result". The sandboxed program never sees it.
- Tests are fetched by the agent and never mounted where the program can read the expected output.
- Compile in a sandbox as well: a compiler given hostile source can consume all memory or include files such as `/etc/passwd`.

### 5. A runner with limits
This sketch shows the control flow for trusted snippets. It uses only process limits, which are **not** a security boundary.

```python
import resource, subprocess, sys, tempfile, time

def limits(cpu_s, memory_mb, output_kb):
    def apply():
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 1))
        resource.setrlimit(resource.RLIMIT_AS, (memory_mb << 20,) * 2)
        resource.setrlimit(resource.RLIMIT_FSIZE, (output_kb << 10,) * 2)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    return apply

def same_tokens(got, want):                         # ignores trailing spaces and newlines
    return got.split() == want.split()

def run_one(source, stdin, cpu_s=1, wall_s=3, memory_mb=256, output_kb=64):
    with tempfile.TemporaryDirectory() as box, tempfile.TemporaryFile() as out:
        with open(f"{box}/main.py", "w") as f:
            f.write(source)
        started = time.monotonic()
        try:
            p = subprocess.run([sys.executable, "-I", "main.py"], input=stdin.encode(), cwd=box,
                               stdout=out, stderr=subprocess.PIPE, timeout=wall_s, env={},
                               start_new_session=True,
                               preexec_fn=limits(cpu_s, memory_mb, output_kb))
        except subprocess.TimeoutExpired:
            return "time limit (wall)", ""
        size = out.seek(0, 2)
        out.seek(0)
        text = out.read().decode(errors="replace")
        if p.returncode == 0:
            return "ok", text
        if size >= output_kb << 10:
            return "output limit", ""
        if p.returncode < 0 and time.monotonic() - started >= cpu_s * 0.9:
            return "time limit (cpu)", ""
        return ("memory limit" if b"MemoryError" in p.stderr else "runtime error"), ""

def judge(source, tests):
    for number, (given, expected) in enumerate(tests, 1):
        status, text = run_one(source, given)
        if status != "ok":
            return f"{status} on test {number}"
        if not same_tokens(text, expected):
            return f"wrong answer on test {number}"     # do not reveal the hidden input
    return "accepted"

tests = [("1 2\n", "3\n"), ("5 7\n", "12\n")]
cases = {
    "print(sum(map(int, input().split())))": "accepted",
    "print(3)": "wrong answer on test 2",
    "while True: pass": "time limit (cpu) on test 1",
    "x = bytearray(1 << 30)": "memory limit on test 1",
    "print('x' * 10**6)": "output limit on test 1",
    "1/0": "runtime error on test 1",
}
for source, verdict in cases.items():
    got = judge(source, tests)
    print(f"{verdict:28} <- {source}")
    assert got == verdict, (source, got)
```

In production replace `subprocess.run` with the sandbox. With `isolate`, for example, the command sets time, wall time, control-group memory and process limits, and writes a metadata file from which the verdict is computed.

### 6. Security checklist
1. No network inside the box. Block the cloud metadata address from the host too.
2. A new writable directory for each run, everything else read-only; limited disk, inodes and processes (fork bombs).
3. Patched hosts, replaced daily or after a set number of jobs; a VM boundary between tenants.
4. Limits on source size, output, compile time and submissions per user ([[rate-limiting]]).
5. Escape attempts are alerts. Assume one will work some day, and make sure that such a host holds nothing worth taking.

### 7. Fair timing and bursts
- One core per run, no overcommitment, frequency scaling off, the same machine type for the whole contest, and time limits with a margin over a reference solution. Rerun results close to the limit.
- Scale on the age of the oldest job. Start workers *before* a contest, since new machines take minutes. Rejudges and practice use spare capacity only.
- A worker that dies loses its lease and the job runs again. Results are written with `(submission_id, attempt)`, so late duplicates are harmless ([[idempotency-and-exactly-once]]).

## Trade-offs
- **Container with filters, gVisor or microVM:** stronger isolation costs start-up time, system-call speed or compatibility. For anonymous users, choose a stronger boundary than a plain container.
- **All tests or stop at the first failure:** full results teach more; stopping saves capacity.
- **New box each time or a warm pool:** warm pools remove start delay. Reuse the environment, never the writable state.
- **Exact timing or density:** packing runs on shared cores is cheap and makes verdicts vary.

## Gotchas
- Memory limits per process miss programs that fork. Use control groups.
- Killing the parent leaves children running. Kill the whole group or namespace.
- Interpreted languages need their own limits. Publish the multipliers.
- Error text can leak hidden input. Show details only for sample tests.
- A failing worker that answers "runtime error" punishes users. Keep internal errors separate and page on them.
- Users read the clock, the core count or old temporary files to pass data between tests.
- Plagiarism checks need the stored sources, and those are personal data with a retention period.

## Related
- [[design-job-scheduler]] - leases, retries and priorities
- [[background-jobs-and-queues]] - the queue in front of the workers
- [[containers-and-docker]] - what a container does and does not isolate
- [[design-leaderboard]] - the contest scoreboard
- [[threat-modeling]] - reasoning about hostile code

## References
- isolate, sandbox for programming contests: https://github.com/ioi/isolate
- isolate manual page: https://www.ucw.cz/isolate/isolate.1.html
- gVisor, Introduction to the architecture: https://gvisor.dev/docs/architecture_guide/intro/
