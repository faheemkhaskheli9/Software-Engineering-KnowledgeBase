---
title: Build systems, caching and reproducible builds
category: practices
tags: [build-system, bazel, make, incremental-build, remote-cache, hermetic, reproducible-builds, ci]
use_cases:
  - "CI rebuilds and retests everything for a one-line change"
  - "a build passes on my machine and fails in CI"
  - "decide whether to move from npm scripts or Make to Bazel, Gradle, Nx or similar"
  - "the build cache returned stale or wrong output"
  - "produce bit-for-bit identical artifacts from the same source"
status: draft
last_verified: 2026-12-25
sources:
  - https://bazel.build/remote/caching
  - https://bazel.build/basics/hermeticity.md
  - https://cacm.acm.org/practice/using-remote-cache-service-for-bazel
  - https://reproducible-builds.org/specs/source-date-epoch
  - https://reproducible-builds.org/docs/timestamps/
---

# Build systems, caching and reproducible builds

## Summary
A build system runs a graph of steps and skips those whose inputs have not changed. Skipping safely depends on one thing: each step must declare everything that can affect its output. With complete declarations you get correct incremental builds, parallelism, and a cache shared between CI and laptops. Without them you get stale results that people "fix" with a clean build. Start with your language's own tool, and adopt a multi-language system such as Bazel when build time or repository size justifies the effort.

## Key concepts
- **Action (task):** a command with declared inputs, outputs, environment and tools.
- **Dependency graph:** actions linked by files. Its longest chain is the shortest possible build, however many machines you add.
- **Timestamps or content hashes:** Make compares modification times; most newer tools hash content, so touching a file or switching branches back rebuilds nothing.
- **Early cut-off:** when a rebuilt step gives identical output, steps after it need not run.
- **Hermetic build:** the result depends only on declared inputs: pinned tools and dependencies, no network, no undeclared environment.
- **Sandboxing:** running an action where it can see only declared inputs, so a missing declaration fails at once.
- **Remote cache:** an action cache maps the hash of an action to its result, and a content-addressable store keeps the files. Bazel's works over plain HTTP `GET` and `PUT`.
- **Remote execution:** runs the actions themselves on a pool of machines.
- **Reproducible build:** anyone who builds the same source with the same tools gets identical bytes. `SOURCE_DATE_EPOCH` is the common convention for replacing "now" in outputs.

## When to use / scenarios
- **One language, small to medium repository:** use its normal tool (Cargo, Go, Gradle, npm scripts) and cache its directories in CI.
- **Many packages in one repository:** use a tool that finds affected projects and caches tasks ([[monorepo-vs-polyrepo]]).
- **Several languages with generated code, and long builds:** Bazel or a similar system with a remote cache.
- **Security-sensitive releases:** reproducible builds let a third party confirm that a binary matches its source ([[software-supply-chain-security]]).
- **When NOT to:** do not adopt a heavyweight system for a build of a few minutes. Measure first; splitting a slow test suite or fixing one slow step may be all you need.

## How it works / example
```
key = hash(command + tool version + declared env + hash of each input file)
          |
   in action cache? --yes--> fetch outputs by hash from the store -> done
          | no
   run in sandbox -> store outputs + result under key
```

A working miniature shows why keys, early cut-off and sandboxing matter:

```python
import hashlib, json

def digest(data):
    return hashlib.sha256(data.encode()).hexdigest()

class Build:
    def __init__(self, sandbox=True):
        self.files, self.rules = {}, {}
        self.actions, self.store, self.ran = {}, {}, []   # action cache, content store, log
        self.sandbox = sandbox

    def rule(self, out, inputs, fn, version="1"):
        self.rules[out] = (inputs, fn, version)

    def get(self, name):
        if name not in self.rules:
            return self.files[name]
        inputs, fn, version = self.rules[name]
        values = {i: self.get(i) for i in inputs}
        key = digest(json.dumps([name, version, {i: digest(v) for i, v in values.items()}],
                                sort_keys=True))
        if key not in self.actions:
            visible = values if self.sandbox else {**self.files, **values}
            result = fn(visible)
            self.ran.append(name)
            self.actions[key] = digest(result)
            self.store[digest(result)] = result
        return self.store[self.actions[key]]

    def build(self, name):
        self.ran = []
        return self.get(name), self.ran

def compile_c(f):
    lines = f["main.c"].splitlines()
    return "obj:" + ";".join(l for l in lines if not l.startswith("//"))

b = Build()
b.files = {"main.c": "// v1\nreturn VERSION", "version.h": "3"}
b.rule("main.o", ["main.c"], compile_c)
b.rule("app", ["main.o", "version.h"], lambda f: f["main.o"].replace("VERSION", f["version.h"]))

assert b.build("app") == ("obj:return 3", ["main.o", "app"])
assert b.build("app")[1] == []                                   # nothing changed
b.files["main.c"] = "// new comment\nreturn VERSION"
assert b.build("app")[1] == ["main.o"]                           # early cut-off: no relink
b.files["version.h"] = "4"
assert b.build("app") == ("obj:return 4", ["app"])
b.files["version.h"] = "3"
assert b.build("app")[1] == []                                   # old result still in cache

def forgets_header(f):                                           # reads an undeclared file
    return f["main.o"].replace("VERSION", f["version.h"])
bad = Build(sandbox=False)
bad.files = {"main.c": "return VERSION", "version.h": "3"}
bad.rule("main.o", ["main.c"], compile_c)
bad.rule("app", ["main.o"], forgets_header)
bad.build("app")
bad.files["version.h"] = "4"
assert bad.build("app")[0] == "obj:return 3"                     # stale and silent
bad.sandbox, bad.actions = True, {}
try:
    bad.build("app")
except KeyError as e:
    print("sandbox caught undeclared input", e)
else:
    raise AssertionError("the sandbox should have failed")
```

**Order of improvements for a slow CI:**
1. Get a timing profile, and list the longest chain and the least useful steps.
2. Cache downloaded dependencies, with the lock file's hash as the key.
3. Run only what a change affects; keep a full run on the main branch or nightly.
4. Share a task cache. Let only trusted CI jobs write to it, and let everyone else read.
5. Split large targets, so one change invalidates less.

**For identical bytes:** pin tools by digest, sort file lists, set `SOURCE_DATE_EPOCH`, remove absolute paths and random IDs, then build twice in different directories and compare hashes.

## Trade-offs
- **Fine or coarse targets:** many small ones cache and parallelise well, and need more build files, which generators can maintain.
- **Hermetic or convenient:** strictness makes builds trustworthy; it needs wrappers for tools that expect the network or a home directory.
- **Remote cache:** saves computing time and costs transfer; for quick actions with large outputs, downloading may be slower than rebuilding.
- **General or language-native tool:** Bazel handles many languages uniformly, yet editors, package managers and new hires know the native ones better.

## Gotchas
- A cache key without the compiler version, target platform or a relevant variable gives wrong hits that look like random bugs.
- Anyone who can write to the shared cache can put code into your release. Require authentication, and build releases without untrusted cache entries.
- Tests that read the clock, the network or a shared database are not cacheable. Mark them or fix them ([[flaky-tests]]).
- "Run clean and try again" as normal advice means that some dependency is undeclared. Find it.
- Container layers are a cache too: copying all source before installing dependencies defeats it ([[containers-and-docker]]).
- An unlimited cache grows for ever. Set expiry and watch the hit rate; a falling rate often points to a timestamp in an input.

## Related
- [[ci-cd-pipelines]] - where build time is felt most
- [[monorepo-vs-polyrepo]] - repository layout and affected-only builds
- [[containers-and-docker]] - layer caching and image builds
- [[software-supply-chain-security]] - provenance and verifiable builds
- [[compilers-and-interpreters]] - what the individual steps do

## References
- Bazel, Remote caching: https://bazel.build/remote/caching
- Bazel, Hermeticity: https://bazel.build/basics/hermeticity.md
- ACM, Using remote cache service for Bazel: https://cacm.acm.org/practice/using-remote-cache-service-for-bazel
- Reproducible Builds, SOURCE_DATE_EPOCH: https://reproducible-builds.org/specs/source-date-epoch
- Reproducible Builds, Timestamps: https://reproducible-builds.org/docs/timestamps/
