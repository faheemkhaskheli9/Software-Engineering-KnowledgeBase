---
title: Modular monolith
category: architecture
tags: [modular-monolith, modules, boundaries, packwerk, import-linter, bounded-context, monolith, dependency-rules]
use_cases:
  - "structure a new product as one deployable without it turning into a big ball of mud"
  - "stop teams reaching into each other's tables and internals inside our monolith"
  - "enforce module boundaries in CI so a later split into services stays possible"
  - "decide whether to extract a module into a service or keep it in-process"
status: stable
last_verified: 2026-12-24
sources:
  - https://martinfowler.com/bliki/MonolithFirst.html
  - https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
  - https://github.com/Shopify/packwerk
  - https://import-linter.readthedocs.io/
  - https://www.kamilgrzybek.com/blog/posts/modular-monolith-primer
  - "Sam Newman, Monolith to Microservices (O'Reilly, 2019), ch. 1"
---

# Modular monolith

## Summary
A modular monolith is one deployable application split into modules that each
own one business capability, its data and a small public interface; other
modules may use only that interface. It keeps the simple operations of a
monolith (one build, one deploy, in-process calls, local transactions) while
getting most of the maintainability that teams seek from microservices. The
boundaries are enforced by tooling in CI, not by good intentions, so a module
can later be extracted into a service if a real need appears.

## Key concepts
- **Module = bounded context**: draw modules around business capabilities (billing, catalog, shipping), not technical layers (controllers, models). See [[domain-driven-design]].
- **Public API per module**: a facade, service interface or published events. Everything else (models, repositories, helpers) is private to the module.
- **Data ownership**: each module owns its tables or schema. Other modules never join or write to them; they call the owning module's API or keep a read copy from its events.
- **Dependency direction**: modules form a directed acyclic graph. Cycles mean the boundary is wrong; break them by merging modules, moving code, or inverting the dependency with an event or interface.
- **Enforced boundaries**: static checks fail the build on a forbidden import or a cycle. Shopify's `packwerk` (Ruby) and `import-linter` (Python) are examples; ArchUnit does the same for Java.
- **In-process communication**: direct calls through the public API are fine and fast; in-process events decouple modules that only need to react.

## When to use / scenarios
- Default for a new product or a team under roughly a few dozen engineers, where independent deployment is not yet a bottleneck ([[monolith-vs-microservices]]).
- An existing monolith where changes ripple everywhere: modularise in place first, before or instead of splitting ([[migrating-monolith-to-services]]).
- When a later split is plausible but uncertain: a module with a clean API and its own data is the cheapest thing to extract.
- Not enough on its own when parts need different scaling profiles, runtimes, release cadences or fault isolation (a crash or memory leak still takes down the whole process); extract that module into a service.

## How it works / example
Layout: each module exposes `api.py`; everything else is private.

```
app/
  billing/   api.py  models.py  repository.py
  catalog/   api.py  models.py
  shipping/  api.py  ...
```

A minimal boundary check, the idea behind import-linter and packwerk: a
module may import another module only through its `api`, and the module graph
must have no cycles.

```python
import ast

SOURCES = {  # path -> source, paths start at the root package; in CI, walk app/ instead
    "app/billing/service.py": "from app.catalog import api\nfrom .repository import save\n",
    "app/billing/models.py": "",
    "app/shipping/service.py": "from app.billing.models import Invoice\n",  # reaches into internals
    "app/catalog/api.py": "from app.shipping.api import quote\n",
    "app/shipping/api.py": "from ..catalog.api import price_of\n",  # cycle catalog <-> shipping
}

def imports(path, code, modules):
    """Yield (importing module, imported module, submodule) for each import across modules."""
    package = path.split("/")[:-1]                    # app/billing/service.py -> [app, billing]
    for node in ast.walk(ast.parse(code)):
        if isinstance(node, ast.ImportFrom):
            base = package[:len(package) - node.level + 1] if node.level else []   # relative import
            base = base + (node.module.split(".") if node.module else [])
            names = [base + [alias.name] for alias in node.names]
        elif isinstance(node, ast.Import):
            names = [alias.name.split(".") for alias in node.names]
        else:
            continue
        me = package[1] if len(package) > 1 else path
        for parts in names:
            if parts[0] == package[0] and len(parts) > 1 and parts[1] in modules and parts[1] != me:
                yield me, parts[1], parts[2] if len(parts) > 2 else None

def check(sources):
    errors, graph = [], {}
    modules = {p.split("/")[1] for p in sources if p.count("/") > 1}
    for path, code in sources.items():
        for src, dst, sub in imports(path, code, modules):
            graph.setdefault(src, set()).add(dst)
            if sub != "api":
                errors.append(f"{path}: imports {dst}{'.' + sub if sub else ''}; use {dst}.api")
    state = {}  # each module is visited once; "open" = on the current path
    def visit(node, stack):
        state[node] = "open"
        for nxt in sorted(graph.get(node, ())):
            if state.get(nxt) == "open":
                errors.append("cycle: " + " -> ".join(stack[stack.index(nxt):] + [nxt]))
            elif nxt not in state:
                visit(nxt, stack + [nxt])
        state[node] = "done"
    for start in sorted(graph):
        if start not in state:
            visit(start, [start])
    return sorted(set(errors))

problems = check(SOURCES)
for p in problems:
    print(p)
assert "app/shipping/service.py: imports billing.models; use billing.api" in problems
assert "cycle: catalog -> shipping -> catalog" in problems
assert not any("catalog.api" in p or "repository" in p for p in problems)   # allowed imports pass
```

The search visits each module once, so it stays fast on large graphs. If there are
cycles it reports at least one, not every one: fix it and run the check again.

With import-linter the same rules are configuration (`independence`,
`layers`, `protected` and `forbidden` contracts) run as `lint-imports` in CI.
Packwerk itself checks only declared dependencies; other checks, such as
privacy, come from extension gems.

## Trade-offs
- **Shared database vs schema per module**: one database with per-module schemas keeps local transactions and simple ops; strict ownership makes extraction easy but cross-module queries need an API or read model.
- **Synchronous calls vs in-process events**: calls are simple and consistent; events reduce coupling and prepare for a split but add ordering and failure handling ([[event-driven-architecture]]).
- **Granularity**: few large modules are easy to keep acyclic; many small ones give finer ownership but more interfaces to maintain.
- **Modular monolith vs microservices**: in-process calls and one deploy versus independent deploys, scaling and fault isolation at the cost of network and data consistency problems.

## Gotchas
- Boundaries that are not checked in CI erode within months; one convenient import becomes the norm.
- Cross-module joins and foreign keys quietly couple data; they are the hardest part to undo when extracting a service.
- A "shared" or "common" module that grows business logic becomes a hidden coupling hub; keep it to genuinely generic utilities.
- Modules by layer (all controllers, all models) are not modules; a feature change still touches every one.
- Long builds and test runs still slow everyone; invest in incremental builds and per-module test selection.

## Related
- [[monolith-vs-microservices]] - when one deployable is enough and when to split.
- [[domain-driven-design]] - bounded contexts give module boundaries.
- [[layered-hexagonal-clean-architecture]] - internal structure inside each module.
- [[migrating-monolith-to-services]] - extracting a module once a split is justified.
- [[coupling-cohesion-and-design-principles]] - the coupling rules the boundary checks enforce.
- [[event-driven-architecture]] - in-process events between modules.

## References
- Martin Fowler, "MonolithFirst": https://martinfowler.com/bliki/MonolithFirst.html
- Shopify Engineering, "Deconstructing the Monolith": https://shopify.engineering/deconstructing-monolith-designing-software-maximizes-developer-productivity
- packwerk: https://github.com/Shopify/packwerk
- import-linter documentation: https://import-linter.readthedocs.io/
- Kamil Grzybek, "Modular Monolith: A Primer": https://www.kamilgrzybek.com/blog/posts/modular-monolith-primer
- Sam Newman, *Monolith to Microservices*, O'Reilly, 2019, ch. 1.
