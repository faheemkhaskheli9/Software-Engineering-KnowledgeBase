---
title: Scalable AI inference architecture
category: system-design
tags: [llm-serving, inference, continuous-batching, kv-cache, autoscaling, admission-control, ttft, goodput]
use_cases:
  - "serve a language model with predictable streaming latency under bursty traffic"
  - "size replicas by token workload and KV cache rather than request count alone"
  - "choose model parallelism versus independent replicas and prevent overload"
status: draft
last_verified: 2026-12-31
sources:
  - https://docs.vllm.ai/en/latest/design/metrics/
  - https://docs.vllm.ai/en/latest/serving/parallelism_scaling/
  - https://docs.vllm.ai/en/stable/serving/data_parallel_deployment/
  - https://docs.vllm.ai/en/latest/design/prefix_caching/
---

# Scalable AI inference architecture

## Summary
Scalable AI inference architecture serves model requests within measured latency, quality and cost constraints while keeping GPU memory and queues bounded. Separate admission, routing and serving so each can scale and fail independently. Autoregressive generation requires token-aware capacity planning rather than treating all HTTP requests as equal.

## Key concepts
- **Prefill and decode:** prompt processing and sequential output generation have different compute and memory profiles. Continuous batching schedules new and existing requests together at iteration boundaries; chunked prefill can reduce interference, but benchmark it.
- **TTFT**, time to first token; **TPOT**, average time per output token after the first; **ITL**, intervals between streamed outputs; end-to-end completion latency. Do not equate these when a streamed output bundles tokens.
- **Goodput:** successful completions satisfying all declared SLOs divided by elapsed time. Report throughput, quality and rejection rates beside it, including rejected eligible arrivals in the availability denominator.
- **KV capacity:** for a conventional decoder with grouped-query attention, raw bytes per cached token approximately equal 2 × layers × KV heads × head dimension × bytes per element. Actual allocation also depends on model layout, cache quantization, block rounding, parallelism, weights, activations and runtime overhead; measure on the target engine.
- **Parallelism:** replicate a model that fits for throughput; tensor/pipeline parallelism split a replica to fit or speed it, but introduce communication or pipeline bubbles. MoE deployments can have synchronization across groups; not every data-parallel rank is independent.
- **Routing:** partition pools by model version and hardware; use queue work and KV headroom, not just connection count. Prefix affinity can help if privacy boundaries and load balance allow it.

## When to use / scenarios
Use for variable prompt and output lengths, streaming chat, concurrent customers and model-version deployments. Separate interactive traffic from asynchronous bulk work when their SLOs compete. For a low-volume single-model internal service, start with one replica and a bounded queue; adding distributed inference prematurely increases operational cost.

## How it works / example
```text
client -> gateway (auth, quota, deadline, token validation)
       -> admission (bounded queue + reserved token budget)
       -> model/version router -> healthy model replicas
       <- streaming tokens      <- metrics and cancellation
                               -> autoscaler and rollout controller
```

Example admission model: reserve the maximum context footprint when a request is admitted and release it once when work actually stops. This conservative token-count model does not simulate GPU kernels, shared prefixes or exact block allocation. A distributed admission ledger needs atomic reservation, expiration and reconciliation with worker leases.

```python
from dataclasses import dataclass

@dataclass(frozen=True)
class Request:
    request_id: str
    prompt: int
    max_output: int

class Replica:
    def __init__(self, token_capacity, max_requests):
        self.capacity = token_capacity
        self.max_requests = max_requests
        self.active = {}

    def admit(self, request):
        if request.prompt < 1 or request.max_output < 1:
            raise ValueError("invalid token limits")
        if request.request_id in self.active:
            return self.active[request.request_id] == request
        reserved = sum(r.prompt + r.max_output for r in self.active.values())
        if (len(self.active) >= self.max_requests or
                reserved + request.prompt + request.max_output > self.capacity):
            return False
        self.active[request.request_id] = request
        return True

    def finish(self, request_id):
        self.active.pop(request_id, None)

replica = Replica(token_capacity=100, max_requests=3)
assert replica.admit(Request("a", 30, 30))
assert replica.admit(Request("a", 30, 30))  # idempotent retry
assert not replica.admit(Request("a", 31, 30))  # conflicting retry
assert not replica.admit(Request("b", 35, 10))
assert replica.admit(Request("c", 15, 15))
replica.finish("a")
replica.finish("a")
assert replica.admit(Request("b", 35, 10))
assert sum(r.prompt + r.max_output for r in replica.active.values()) <= 100
```

Benchmark prompt/output length distributions and concurrency, cold starts, burst arrival rates and slow streaming clients. At each load level measure p95 TTFT/TPOT, completion/error rates, queue age, cache occupancy, GPU memory and cost per successful request. Scale before a sustained queue age breach; include startup and model loading time, and drain existing streams before removing a replica. Roll back if quality or goodput deteriorates.

## Trade-offs
- More replicas improve throughput and fault tolerance but duplicate weights and reduce individual cache locality.
- Larger batches may improve aggregate utilization while hurting first-token latency; cap queue age and measure both.
- Reserving maximum output tokens protects headroom but can underutilize cache; dynamic allocation needs eviction and overload control.
- Split prefill/decode pools only when measured gains justify cache transfer, network and operational complexity.

## Gotchas
- GPU utilization alone is insufficient for scaling: memory saturation, request queue age and token mixes may dominate.
- Retry only before observable output or use application-level resume semantics; replaying partial streams can duplicate output.
- Cancellation must reach the engine; releasing a reservation while the GPU is still working causes overcommit.
- Prefix caches cross privacy boundaries unless isolated. See [[multi-tenant-ai-platforms]].
- Never present synthetic token capacity as a measured GPU benchmark; publish actual hardware, model, engine version and workload before making capacity claims.

## Related
- [[capacity-planning-and-autoscaling]] - scaling policies and load measurement.
- [[backpressure-and-load-shedding]] - bounded work and overload response.
- [[gpu-cluster-scheduling]] - allocating device resources before serving.
- [[multi-tenant-ai-platforms]] - tenant admission and isolation.
- [[observability-logs-metrics-traces]] - operational telemetry.
- [[load-balancing]] - choosing a healthy destination.

## References
- vLLM metrics, parallelism and data parallel deployment documentation (see sources).
- vLLM automatic prefix caching design (see sources).
