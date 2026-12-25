---
title: Micro-frontends
category: frontend
tags: [micro-frontends, module-federation, import-maps, web-components, iframe, independent-deployment, monorepo, frontend-architecture, app-shell]
use_cases:
  - "several teams want to deploy parts of one web app independently"
  - "decide whether a large frontend should be split or stay one app"
  - "embed a widget owned by another team or a third party in our page"
  - "replace an old frontend piece by piece"
status: stable
last_verified: 2026-12-24
sources:
  - https://martinfowler.com/articles/micro-frontends.html
  - https://module-federation.io/
  - https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/script/type/importmap
  - https://developer.mozilla.org/en-US/docs/Web/API/Web_components
  - https://arxiv.org/html/2501.18225v1
---

# Micro-frontends

## Summary
Micro-frontends split one web product into parts that separate teams build, test and deploy on their own, then compose into one page or site. The benefit is organisational: teams release without waiting for each other. The price is paid by users and by a platform team, in duplicated code, inconsistent UI, harder testing and runtime version conflicts. Most products are better off with one well-modularised app; split only when coordinating releases is the measured bottleneck.

## Key concepts
- **Vertical split:** each team owns whole pages or routes. Simple and usually right. **Horizontal split:** several teams' fragments on the same page. Much harder.
- **Shell (host):** the thin app that owns navigation, login state and loading of the parts.
- **Composition point:** build time (packages), server or edge (assemble HTML), or runtime in the browser.
- **Module Federation:** loads code from separately deployed builds at runtime and shares libraries such as React. Version 2 also works outside webpack.
- **Import map:** a web standard that maps bare module names to URLs, so one deployed file decides which version is live.
- **Web component / iframe:** framework-neutral boundaries. An iframe gives real isolation, with limits on layout and communication.
- **Contract:** what crosses the boundary: mount and unmount functions, props, events, URL shape, design tokens.

## When to use / scenarios
- Many teams (not many components) on one frontend, with releases blocked by each other.
- Strangler migration from an old frontend, route by route ([[migrating-monolith-to-services]]).
- Third-party or untrusted widgets: use a sandboxed iframe.
- When NOT: one to three teams, or the wish to use several frameworks. Try first: a modular app with enforced boundaries, code ownership per folder, affected-only CI and feature flags ([[monorepo-vs-polyrepo]], [[feature-flags]]). That gives most of the independence at none of the runtime cost.

## How it works / example

| Composition | Independent deploy | Runtime cost | Good for |
|---|---|---|---|
| Packages in one build | No, the host must rebuild | Lowest | Shared components |
| Separate apps per route behind one proxy | Yes | Full page load between apps | Default choice for vertical splits |
| Server or edge fragments | Yes | Low; needs composition infrastructure | Content-heavy, SEO pages |
| Module Federation or import maps | Yes | Extra requests, possible duplicate libraries | App-like UI with a shared shell |
| Iframe | Yes | A whole document each | Untrusted or legacy content |

Route-level split at the proxy (each app is deployed on its own):

```
location /account/  { proxy_pass http://account-frontend; }
location /shop/     { proxy_pass http://shop-frontend; }
location /          { proxy_pass http://shell-frontend; }
```

With runtime composition, the shared-library decision is the part that goes wrong. A model of it, with a check to run before a deploy:

```python
def parse(v):
    return tuple(int(x) for x in v.split("."))

def satisfies(version, wanted):
    """Caret ranges from 1.0.0 up: ^18.2.0 accepts 18.x at or above 18.2.0. (0.x carets are narrower.)"""
    low = parse(wanted.removeprefix("^"))
    return parse(version)[0] == low[0] and parse(version) >= low

def resolve(parts, library, singleton):
    """parts: name -> (bundled version, accepted range). Returns name -> version used."""
    newest = max((v for v, _ in parts.values()), key=parse)
    chosen = {}
    for name, (bundled, wanted) in parts.items():
        if satisfies(newest, wanted):
            chosen[name] = newest                       # shared, downloaded once
        elif singleton:
            raise ValueError(f"{name} needs {library} {wanted}, but {newest} would be loaded for everyone")
        else:
            chosen[name] = bundled                      # works, but users download a second copy
    return chosen

parts = {"shell": ("18.3.1", "^18.2.0"), "cart": ("18.2.0", "^18.2.0")}
assert set(resolve(parts, "react", singleton=True).values()) == {"18.3.1"}

parts["search"] = ("19.0.0", "^19.0.0")                 # one team upgrades on its own
try:
    resolve(parts, "react", singleton=True)
    raise SystemExit("conflict must be detected")
except ValueError as e:
    print("block this deploy:", e)
assert len(set(resolve(parts, "date-lib", singleton=False).values())) > 1    # duplicates instead
```

So "independent" teams still have to coordinate major upgrades of any library that must exist only once per page.

Rules that keep it workable: parts communicate through the URL and a few documented events, never a shared global store; every part has an error boundary and a timeout, so one failure does not blank the page; the design system is a versioned package; and a budget caps total JavaScript for the composed page.

## Trade-offs
- **Autonomy vs consistency:** each team moving on its own drifts in look, accessibility and behaviour. A design system and shared end-to-end checks counter that.
- **Shared libraries vs isolation:** sharing saves bytes and couples upgrades; isolating frees teams and costs users download time.
- **Vertical vs horizontal:** vertical gives clean ownership with some duplicated headers; horizontal gives a seamless page with constant integration work.
- **Runtime vs build-time composition:** runtime means instant independent releases and failures seen first by users; build time is type-checked, with one shared release.

## Gotchas
- Two copies of React on one page break hooks and context, with confusing errors.
- CSS leaks across parts. Scope styles by CSS modules, prefixes or shadow DOM.
- Each part passes its own tests and the composed page is broken. Test the composition too ([[end-to-end-and-ui-testing]]).
- Remote entry files cached for long keep users on old versions; do not cache the manifest, and cache hashed chunks forever ([[http-caching]]).
- Old and new versions of parts coexist while tabs stay open, so contracts must be backward compatible.
- Loading scripts from another team's or company's origin gives them full access to the page. Use a sandboxed iframe for anything you do not trust ([[browser-security-cors-csp-headers]]).
- Splitting by technical layer or widget instead of by business area makes every feature touch several teams.

## Related
- [[monorepo-vs-polyrepo]] - independence without a runtime split.
- [[modular-monolith]] - the same argument for the backend.
- [[monolith-vs-microservices]] - team-driven splitting in general.
- [[rendering-strategies-csr-ssr-ssg]] - composition on the server or in the browser.
- [[web-performance]] - budgets for the composed page.
- [[frontend-state-management]] - what not to share.
- [[design-systems-and-component-libraries]] - keeping separately built screens consistent

## References
- Cam Jackson, "Micro Frontends" (martinfowler.com, 2019).
- Module Federation documentation; "Toward Bundler-Independent Module Federations" (arXiv 2501.18225).
- MDN: import maps, web components.
