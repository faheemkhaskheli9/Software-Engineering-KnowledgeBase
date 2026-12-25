---
title: Virtual memory and paging
category: fundamentals
tags: [virtual-memory, paging, page-fault, swap, oom-killer, overcommit, mmap, copy-on-write, tlb, rss]
use_cases:
  - "find out why the kernel OOM killer stopped our process while the host still showed free memory"
  - "explain the difference between virtual size, resident size and shared memory of a process"
  - "decide whether to read a large file with mmap or with ordinary reads"
  - "understand why memory use jumps after a pre-fork worker server has run for a while"
  - "stop a database host from stalling because it is swapping"
status: draft
last_verified: 2026-12-25
sources:
  - https://docs.kernel.org/6.1/admin-guide/mm/concepts.html
  - https://docs.kernel.org/7.3/mm/overcommit-accounting.html
  - "Operating Systems: Three Easy Pieces (Remzi and Andrea Arpaci-Dusseau), chapters on paging, TLBs and swapping"
  - "Systems Performance (Brendan Gregg), 2nd ed., chapter 7 Memory"
---

# Virtual memory and paging

## Summary
Every process sees its own private range of addresses. The CPU and the kernel translate those virtual addresses to physical memory in fixed-size pages, and they do it lazily: a page usually gets real memory only when it is first touched. This gives isolation, cheap forks, file mapping and the ability to promise more memory than exists. It also explains most confusing memory incidents: misleading "used memory" numbers, sudden kills, and machines that slow to a crawl instead of failing.

## Key concepts
- **Page:** the unit of mapping, 4 KiB on x86-64 by default. Some CPUs and kernels use a larger base size, so ask the system rather than hard-coding it.
- **Page table:** a multi-level tree, one per process, that maps virtual pages to physical frames plus permission bits (read, write, execute).
- **TLB:** a small CPU cache of recent translations. A miss costs a walk through the page table. Huge pages (2 MiB or 1 GiB on x86-64) cover more memory per entry, which helps large heaps with scattered access.
- **Page fault:** the CPU asks the kernel to resolve an address. A *minor* fault only needs a mapping update (first touch, or a page already in memory). A *major* fault waits for storage. An access with no valid mapping ends in a segmentation fault.
- **Demand paging:** allocating is a promise; memory is assigned on first write. A 1 GiB allocation that is never touched costs almost nothing.
- **Anonymous and file-backed pages:** heap and stack pages have no file behind them and can only be evicted to swap. File pages can be dropped if clean, or written back if dirty.
- **Page cache:** otherwise idle memory holds file data. It is reclaimable, so on Linux read `MemAvailable`, not `MemFree`.
- **Copy-on-write:** after `fork`, parent and child share pages marked read-only; the first write to a page copies it.
- **VSZ, RSS, PSS:** address space reserved; pages resident now (shared ones counted in full); resident pages with shared ones split between their users. Adding up RSS across forked workers overstates the total.
- **Overcommit:** Linux can grant more memory than it has. `vm.overcommit_memory` is 0 (a heuristic that refuses obvious excess, the default), 1 (always grant) or 2 (strict accounting against a commit limit).
- **OOM killer:** when memory cannot be reclaimed, the kernel picks a process and kills it. A container that hits its own cgroup limit triggers this while the host is still fine.

## When to use / scenarios
- **A container disappears with exit code 137:** suspect the OOM killer first. Compare the cgroup limit with peak usage, and look in the kernel log ([[kubernetes-basics]]).
- **Random reads over a big read-only file, shared by many processes:** `mmap` avoids a copy, and all of them share one set of cached pages.
- **Pre-fork servers:** load read-only data before forking so workers share it.
- **Latency-sensitive services:** keep the working set in RAM, and treat steady swap-in activity as an alert, not a safety net.
- **When NOT to use mmap:** for files that another process may truncate (access past the end raises SIGBUS), on 32-bit address spaces, or where you need control over I/O errors and flush timing. Databases often manage their own buffer pool for that reason.
- **When NOT to tune this at all:** if the heap itself keeps growing, find the leak first ([[memory-and-performance]]). Kernel settings only move the date of the failure.

## How it works / example
```
load from 0x7f3a_1234_5678
   |
   +-- split: virtual page number | offset in page
   |
   +-- TLB hit? ------------ yes -> physical address -> CPU caches -> RAM
   |        no
   +-- walk page table
            mapped, allowed   -> fill TLB, retry
            not mapped yet    -> minor fault: zeroed frame, or page already cached
            on disk           -> major fault: read it, thread sleeps
            write to CoW page -> copy the page, retry
            no valid mapping  -> SIGSEGV
```

A page-replacement simulation shows why swapping falls off a cliff rather than degrading slowly. With a loop over N pages, least-recently-used eviction works perfectly while N frames are available and misses every time when one is taken away.

```python
from collections import OrderedDict

def faults(accesses, frames):
    """Count page faults with least-recently-used replacement."""
    resident, n = OrderedDict(), 0
    for page in accesses:
        if page in resident:
            resident.move_to_end(page)
        else:
            n += 1
            if len(resident) == frames:
                resident.popitem(last=False)
            resident[page] = True
    return n

loop = list(range(100)) * 10          # scan 100 pages, ten times
print(faults(loop, 100))              # 100: only the first pass faults
print(faults(loop, 99))               # 1000: every access faults
assert faults(loop, 100) == 100 and faults(loop, 99) == 1000

# mostly-local access degrades gently instead
local = [p for i in range(100) for p in ([i % 10] * 9 + [10 + i % 90])]
assert faults(local, 30) < 0.2 * len(local)
```

Mapping a file and reading it without copying the whole thing into the heap:

```python
import mmap, os, tempfile

page = mmap.PAGESIZE
with tempfile.NamedTemporaryFile(delete=False) as f:
    f.write(b"\0" * (page * 1000) + b"needle" + b"\0" * page)
    path = f.name
with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
    assert m.find(b"needle") == page * 1000   # pages are faulted in as the scan goes
    print(m[page * 1000:page * 1000 + 6])
os.unlink(path)
```

Useful Linux commands while diagnosing:

```sh
grep -E 'MemAvailable|Committed_AS|CommitLimit|Swap' /proc/meminfo
vmstat 1                       # si/so columns: swap in and out per second
grep -E 'Rss|Pss|Swap' /proc/<pid>/smaps_rollup
dmesg | grep -i 'killed process'
```

`Committed_AS` is what has been promised, `CommitLimit` what strict mode (2) would allow: by default swap plus 50% of RAM, changed with `vm.overcommit_ratio` or `vm.overcommit_kbytes`.

## Trade-offs
- **Overcommit:** suits programs that reserve far more than they use and lets a large process fork, but moves failure from a clean allocation error to a kill at an arbitrary later moment. Strict accounting fails early but needs swap or spare RAM to cover promises nobody will redeem.
- **Swap:** gives the kernel somewhere to put cold anonymous pages and buys time to react. If the working set does not fit, latency collapses, which can be worse than a fast restart.
- **Huge pages:** fewer TLB misses, at the cost of internal waste, longer copy-on-write copies, and possible stalls while the kernel finds contiguous memory.
- **mmap or read():** mmap saves a copy and simplifies random access; read() gives explicit errors, predictable read-ahead and no surprise faults on the event-loop thread.

## Gotchas
- Python, JVM and allocator heaps often keep freed memory for reuse, so RSS may not fall after a peak. A plateau is not a leak.
- Copy-on-write sharing decays: CPython reference counts are stored in the objects, so merely reading an object can write to its page. Call `gc.freeze()` before forking and measure PSS over time.
- Zero-filled `malloc` success proves nothing under overcommit. Touch the pages at start-up if you need a guarantee.
- A major fault blocks the whole thread, so an mmap access in an async server can freeze every connection on that loop.
- `free` showing little free memory is normal on a healthy file server; page cache fills it on purpose.
- Setting a container limit equal to average usage guarantees kills at peak. File cache charged to the cgroup also counts, though it is reclaimed first.

## Related
- [[memory-and-performance]] - finding leaks and heavy allocations inside the process
- [[cpu-caches-and-memory-hierarchy]] - the hardware levels below a translated address
- [[processes-threads-and-io-models]] - fork, threads and shared address spaces
- [[containers-and-docker]] - cgroup memory limits
- [[storage-engines-btree-lsm]] - buffer pools compared with relying on the page cache

## References
- Linux kernel docs, Memory concepts overview: https://docs.kernel.org/6.1/admin-guide/mm/concepts.html
- Linux kernel docs, Overcommit accounting: https://docs.kernel.org/7.3/mm/overcommit-accounting.html
- Arpaci-Dusseau, *Operating Systems: Three Easy Pieces*, virtualization of memory
- Brendan Gregg, *Systems Performance*, 2nd ed., ch. 7
