---
title: GPU cluster scheduling and fair admission
category: reliability
tags: [gpu, kubernetes, device-plugin, kueue, mig, time-slicing, gang-scheduling, fair-sharing, quota]
use_cases:
  - "schedule multi GPU jobs across heterogeneous nodes without wasting capacity"
  - "share accelerator capacity between teams while preventing starvation"
  - "choose full GPUs versus MIG partitions or time slicing"
status: draft
last_verified: 2026-12-31
sources:
  - https://kubernetes.io/docs/tasks/manage-gpus/scheduling-gpus/
  - https://kueue.sigs.k8s.io/docs/concepts/fair_sharing/
  - https://kueue.sigs.k8s.io/docs/concepts/admission_fair_sharing/
  - https://docs.nvidia.com/datacenter/cloud-native/gpu-operator/latest/gpu-operator-mig.html
  - https://docs.nvidia.com/datacenter/cloud-native/gpu-operator/25.9.2/gpu-sharing.html
---

# GPU cluster scheduling and fair admission

## Summary
GPU cluster scheduling matches workloads to scarce accelerator resources, topology, quotas and isolation requirements. Admission decides which jobs may consume capacity; placement decides where they execute. Maintaining that distinction avoids both fragmented resources and jobs waiting indefinitely for missing workers.

## Key concepts
- Kubernetes device plugins advertise vendor-specific GPU resources. Request compatible hardware, drivers and memory profiles; an advertised device count does not describe its memory or link bandwidth.
- **Gang admission:** reserve the complete worker resource group for a distributed job, or wait. Partial allocation can deadlock competing jobs. Quota reservation is not the same as successful physical placement.
- **Topology:** accelerator links, NIC locality, node/zone bandwidth and model communication determine whether a placement is practical. Avoid scattering tensor-parallel workers across slow links without benchmarking.
- **Fair sharing:** assign nominal quotas, lend spare capacity under a declared policy, account for usage over time and define reclaim/preemption. Kueue has quota and admission fair-sharing mechanisms; verify feature states against the installed version.
- **Sharing modes:** dedicated GPU for predictable isolation; supported MIG profiles provide partitioned hardware resources; time-slicing improves scheduling flexibility but provides neither memory nor fault isolation among replicas. A time-slice resource count is not guaranteed proportional compute.
- **Admission vs serving:** training jobs often permit queueing/checkpoints; online replicas need uninterrupted capacity and rolling headroom.

## When to use / scenarios
Use when training, batch inference and online serving compete for a limited fleet, or distributed training needs multiple accelerators at once. Start with distinct resource pools and explicit quotas; a single dedicated GPU with one service needs no cluster batch scheduler.

## How it works / example
This standalone discrete-event sketch uses homogeneous GPU slots and cumulative GPU-tick service to select among eligible tenants. It reserves each job atomically; it is not Kueue's algorithm, ignores topology and supports no preemption. A job's duration is known only because this is a simulation.

```python
from dataclasses import dataclass

@dataclass(frozen=True)
class Job:
    job_id: str
    tenant: str
    gpus: int
    ticks: int

def simulate(jobs, capacity):
    waiting = list(jobs)
    if capacity < 1 or any(not 1 <= j.gpus <= capacity or j.ticks < 1 for j in jobs):
        raise ValueError("job cannot fit or has invalid duration")
    active, order, usage = [], [], {j.tenant: 0 for j in jobs}
    tick = 0
    while waiting or active:
        active = [(j, end) for j, end in active if end > tick]
        free = capacity - sum(j.gpus for j, _ in active)
        # Charge service only as each tick is consumed.
        while True:
            eligible = [j for j in waiting if j.gpus <= free]
            if not eligible:
                break
            job = min(eligible, key=lambda j: (usage[j.tenant], waiting.index(j)))
            waiting.remove(job)
            active.append((job, tick + job.ticks))
            order.append((tick, job.job_id))
            free -= job.gpus
            assert free >= 0
        for job, _ in active:
            usage[job.tenant] += job.gpus
        tick += 1
    return order, usage

jobs = [Job("a1", "A", 2, 2), Job("a2", "A", 2, 2),
        Job("b1", "B", 2, 2)]
order, usage = simulate(jobs, 2)
assert order == [(0, "a1"), (2, "b1"), (4, "a2")]
assert usage == {"A": 8, "B": 4}
# A two-GPU job is never partially started on a one-GPU cluster.
try:
    simulate(jobs, 1)
except ValueError:
    pass
else:
    raise AssertionError("impossible job admitted")
```

In production, pair a job queue and quota controller with topology-aware placement and per-pool capacity telemetry. Test impossible jobs, failures after reservation, reclaim of borrowed quota, worker disappearance, fragmentation and starvation under continuous small jobs. Use aging or reserved service windows; backfilling without such a rule can starve large jobs indefinitely.

## Trade-offs
- Packing small jobs can increase utilization but fragment capacity needed by larger jobs.
- Dedicated pools simplify SLOs, while borrowing reduces idle time at the cost of reclaim policy complexity.
- Preemption improves priority responsiveness but loses progress unless durable checkpoints exist.
- MIG improves partition isolation on supported hardware but constrains resource shapes and may require disruptive reconfiguration.

## Gotchas
- Namespace quotas cannot ensure a physical topology or GPU memory fit.
- Do not oversubscribe mutually untrusted GPU workloads using time-slicing as an isolation boundary.
- A controller crash between quota reservation and launch can leak capacity; reconcile leases against running workers.
- Fairness depends on metric and horizon; count GPU-seconds, profiles and priority, not only completed jobs.
- Keep online latency capacity protected from batch preemption and driver upgrades.

## Related
- [[kubernetes-basics]] - pods, nodes and scheduling primitives.
- [[capacity-planning-and-autoscaling]] - calculating spare capacity.
- [[scalable-ai-inference-architecture]] - serving-specific resource requirements.
- [[multi-tenant-ai-platforms]] - quotas and isolation boundaries.
- [[cloud-cost-optimization]] - measuring accelerator cost.

## References
- Kubernetes GPU scheduling and Kueue fair-sharing documentation (see sources).
- NVIDIA GPU Operator documentation for MIG and GPU time-slicing (see sources).
