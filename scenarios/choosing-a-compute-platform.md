---
title: Choosing a compute platform (VMs, containers, Kubernetes, serverless, PaaS)
category: scenarios
tags: [compute, virtual-machines, containers, kubernetes, serverless, paas, cloud-run, fargate, lambda, hosting, decision-guide]
use_cases:
  - "decide whether to run on VMs, Kubernetes, a container service or functions"
  - "pick hosting for a new product with a small team"
  - "is Kubernetes worth it for us"
  - "move off Heroku-style hosting or off self-managed servers"
status: stable
last_verified: 2026-12-24
sources:
  - https://docs.aws.amazon.com/decision-guides/latest/compute-on-aws-how-to-choose/choosing-aws-compute-service.html
  - https://learn.microsoft.com/azure/architecture/guide/technology-choices/compute-decision-tree
  - https://docs.cloud.google.com/docs/compute-area/choose-compute-options
  - https://kubernetes.io/docs/concepts/overview/
---

# Choosing a compute platform (VMs, containers, Kubernetes, serverless, PaaS)

## Summary
The choice is mostly about how much of the platform your team will operate, and only then about technology. Default for a normal web app or API: package it as a container and run it on a managed container service or PaaS. Move to functions for small event-driven or rarely used pieces, to Kubernetes when many services and teams need a common platform and you can staff it, and to VMs when you need control of the operating system or hardware.

## Key concepts
- **Responsibility ladder:** VMs (you patch the OS) -> Kubernetes (you run cluster add-ons, upgrades and policy, even when managed) -> managed containers or PaaS (you supply an image) -> functions (you supply code).
- **Container image as the exit:** the same image runs on almost all of these, which keeps the decision reversible ([[containers-and-docker]]).
- **Scaling unit:** VM, pod, container instance or single invocation. Smaller units scale faster and add per-unit limits.
- **Scale to zero:** pay nothing when idle, and accept cold starts.
- **Workload shape:** steady or spiky, request or job, stateless or stateful, seconds or hours, CPU or GPU.
- **Total cost** includes the people. An engineer's month often costs more than the bill you are optimising.

## When to use / scenarios

| Your situation | Start with | Because |
|---|---|---|
| New product, 1-10 engineers, web app plus database | PaaS or managed containers, managed Postgres | Nothing to operate; easy to leave |
| Webhooks, file processing, cron, glue code | Functions | Event triggers, pay per use |
| API with spiky or low traffic | Managed containers that scale to zero | No idle cost, no function packaging limits |
| Steady, high, predictable load | Managed containers or VMs with committed pricing | Per-request pricing is expensive at constant load |
| Dozens of services, several teams, a platform team | Managed Kubernetes | Common deploy, policy and scaling API |
| GPU, special kernel, licensed or legacy software | VMs | Full control |
| Jobs of minutes to hours | Batch service or container jobs | Functions have a maximum duration |
| Static site or SPA | CDN and object storage | No servers at all ([[cdn-and-edge]]) |
| Very low latency worldwide, light logic | Edge functions | Runs near users, with a restricted runtime |
| Must run on-premises or in customers' networks | Kubernetes, or plain VMs with Compose | Portable install target |

- When NOT Kubernetes: nobody on the team wants to own upgrades, networking and access control, or you have fewer than about five services. "We might need it later" is not a reason, since a container image moves later.
- When NOT functions: long-lived connections, large in-memory state, heavy steady traffic, or strict tail latency ([[serverless-architecture]]).

## How it works / example
Ask in this order and stop at the first match:

```python
def choose(w):
    if w.get("static"):
        return "cdn + object storage"
    if w.get("needs_os_control") or w.get("special_hardware"):
        return "virtual machines"
    if w.get("services", 1) >= 15 and w.get("platform_engineers", 0) >= 2:
        return "managed kubernetes"
    if w.get("event_driven") and w.get("max_seconds", 1) <= 300 and not w.get("websockets"):
        return "functions"
    if w.get("max_seconds", 1) > 300:
        return "batch / container jobs"
    return "managed containers or PaaS"

assert choose({"services": 2}) == "managed containers or PaaS"
assert choose({"services": 40}) == "managed containers or PaaS"          # no one to run a cluster
assert choose({"services": 40, "platform_engineers": 3}) == "managed kubernetes"
assert choose({"event_driven": True, "max_seconds": 20}) == "functions"
assert choose({"event_driven": True, "max_seconds": 7200}) == "batch / container jobs"

def cheaper(requests_per_month, seconds, price_per_second, price_per_request, instance_month, instances):
    """Pay-per-use vs always-on. Fill in current prices for your provider and region."""
    usage = requests_per_month * (seconds * price_per_second + price_per_request)
    fixed = instance_month * instances
    return ("pay per use" if usage < fixed else "always on"), round(usage), fixed

# Made-up round prices, to show the shape of the result only.
prices = dict(seconds=0.1, price_per_second=2e-5, price_per_request=2e-7, instance_month=50, instances=2)
assert cheaper(1_000_000, **prices)[0] == "pay per use"
assert cheaper(500_000_000, **prices)[0] == "always on"
print("ok")
```

The thresholds (15 services, 300 seconds) are starting points, not laws; replace them with your numbers.

Mixing is normal: the main API on managed containers, image resizing in functions, the database as a managed service. Avoid running stateful databases yourself on any of these unless that is your business.

Before committing, build one real service end to end on the candidate: deploy, roll back, read logs, connect privately to the database, load test, and estimate the bill at 10x traffic.

## Trade-offs
- **Control vs operations:** each step towards VMs gives more knobs and takes more on-call time.
- **Portability vs integration:** functions wired to provider events are quick to build and hard to move; plain HTTP containers are the opposite.
- **Cost at low vs high use:** pay-per-use wins when idle most of the time; reserved capacity wins at steady load ([[cloud-cost-optimization]]).
- **Cold start vs idle cost:** a minimum of one instance removes most cold starts and the scale-to-zero saving.
- **One platform vs best fit per workload:** each extra platform adds its own deploy, monitoring and permissions to learn.

## Gotchas
- Managed Kubernetes manages the control plane. Node upgrades, ingress, DNS, certificates, policies and add-ons are still yours.
- Functions scale faster than your database: a burst opens thousands of connections ([[database-connection-pooling]]).
- Hidden costs: NAT gateways, load balancers, cross-zone traffic, log ingestion.
- Limits on request size, duration, memory and concurrency differ by provider and change; check the current quota page before designing around one.
- Local disk on container and function platforms is temporary by default and disappears with the instance; use object storage or a database.
- Choosing by CV or conference talk. Write the decision and its numbers down ([[architecture-decision-records]]).

## Related
- [[serverless-architecture]] - functions in depth.
- [[containers-and-docker]] - building the portable image.
- [[kubernetes-basics]] - what you take on with a cluster.
- [[platform-engineering-and-developer-platforms]] - when a platform team makes sense.
- [[cloud-cost-optimization]] - commitments, rightsizing and spot.
- [[capacity-planning-and-autoscaling]] - scaling whichever you choose.
- [[scaling-from-zero-to-millions]] - how the answer changes with growth.

## References
- AWS Decision Guide, "Choosing an AWS compute service".
- Microsoft Azure Architecture Center, "Choose an Azure compute service".
- Google Cloud, "Choose compute options".
- Kubernetes documentation, "Overview".
