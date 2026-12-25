---
title: Design systems and component libraries
category: frontend
tags: [design-system, design-tokens, component-library, theming, dark-mode, ui, accessibility, governance]
use_cases:
  - "every team has built its own button and they all look and behave differently"
  - "add dark mode or a second brand without editing every component"
  - "decide whether to build our own component library or adopt an existing one"
  - "change the props of a shared component used by forty screens without breaking them"
  - "keep Figma and code using the same colours and spacing"
status: draft
last_verified: 2026-12-25
sources:
  - https://www.w3.org/community/design-tokens/2025/10/28/design-tokens-specification-reaches-first-stable-version/
  - https://www.designtokens.org/tr/2025.10/
  - https://www.w3.org/community/reports/design-tokens/CG-FINAL-format-20251028/
  - "Atomic Design (Brad Frost), 2016"
---

# Design systems and component libraries

## Summary
A design system is the shared set of decisions behind an interface: tokens (named colours, spacing, type), accessible components, usage guidance and a way to change all three. The component library is only its code. The value comes from adoption and safe evolution, so treat it as a product with internal customers: start from patterns that are already duplicated, keep semantic tokens between raw values and components, and make upgrades cheap.

## Key concepts
- **Design token:** a named design decision stored as data, such as `color.action.background`. Tools turn it into CSS variables, Swift, Kotlin or Figma styles.
- **Three layers:** *primitive* tokens (`blue.600`), *semantic* tokens that say what a value is for (`action.background`), and optional *component* tokens (`button.background`). Themes swap the semantic layer.
- **Token format:** the Design Tokens Community Group published its first stable version, 2025.10, in October 2025. It is JSON with `$value` and `$type`, and aliases written as `{path.to.token}`. It is a W3C Community Group report, not a W3C Standard.
- **Primitives, components, patterns:** an unstyled dialog with correct focus behaviour; your styled dialog; "how we confirm a deletion".
- **Headless library:** supplies behaviour and accessibility without styles. You add the look.
- **Variants, not booleans:** `variant="danger"` instead of `isRed isBig isGhost`, which permits contradictory combinations.
- **Slots and composition:** letting callers pass content keeps the number of props small.
- **Governance:** who may add a component, how proposals are reviewed, and how versions are released and retired.

## When to use / scenarios
- **Several teams or products share a look:** the same control has been rebuilt repeatedly and accessibility bugs are fixed over and over.
- **Multiple brands, dark mode, white-label customers:** tokens first, components second.
- **Web and native apps:** share tokens and guidance, and write components separately per platform.
- **Small product, one team:** adopt an existing library, theme it, and keep a short page of house rules.
- **When NOT to:** before the product's look has settled, or without a named owner. An unowned library becomes one more inconsistent source. Do not add a component because it might be needed; wait until about three real uses exist.

## How it works / example
```
tokens.json --build--> CSS variables | iOS | Android | design tool
     primitive -> semantic -> (component)
                     ^ theme overrides (dark, brand B)
                               |
   headless behaviour + tokens = components -> patterns -> product screens
                               |
          docs with live examples, visual + accessibility tests, releases
```

A token build in miniature: it resolves aliases, detects cycles, applies a theme and checks text contrast with the WCAG formula, so an unreadable theme fails the build.

```python
import re

base = {
    "blue": {"600": {"$type": "color", "$value": "#1d4ed8"},
             "300": {"$type": "color", "$value": "#93c5fd"}},
    "gray": {"0": {"$type": "color", "$value": "#ffffff"},
             "900": {"$type": "color", "$value": "#111827"}},
    "surface": {"$type": "color", "$value": "{gray.0}"},
    "action": {"bg": {"$type": "color", "$value": "{blue.600}"},
               "text": {"$type": "color", "$value": "{gray.0}"}},
}
dark = {"surface": "{gray.900}", "action.bg": "{blue.300}", "action.text": "{gray.900}"}

def flatten(node, path=()):
    if "$value" in node:
        return {".".join(path): node["$value"]}
    out = {}
    for key, child in node.items():
        if not key.startswith("$"):
            out.update(flatten(child, path + (key,)))
    return out

def resolve(tokens):
    def value(name, seen=()):
        if name in seen:
            raise ValueError("alias cycle: " + " -> ".join(seen + (name,)))
        alias = re.fullmatch(r"\{(.+)\}", tokens[name])
        return value(alias[1], seen + (name,)) if alias else tokens[name]
    return {name: value(name) for name in tokens}

def luminance(hex_):
    rgb = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)

light_tokens = flatten(base)
themes = {"light": resolve(light_tokens), "dark": resolve({**light_tokens, **dark})}
for name, t in themes.items():
    ratio = contrast(t["action.bg"], t["action.text"])
    print(name, t["action.bg"], f"{ratio:.1f}:1")
    assert ratio >= 4.5, f"{name}: button text fails WCAG AA"

css = "\n".join(f"  --{k.replace('.', '-')}: {v};" for k, v in themes["dark"].items()
                if not k.startswith(("blue", "gray")))       # do not ship primitives
print('[data-theme="dark"] {\n' + css + "\n}")
assert "--action-bg: #93c5fd" in css
```

**Changing a widely used component without a big bang:**
1. Add the new prop next to the old one, and map old to new inside the component.
2. Mark the old one deprecated in types and with a lint rule; count the remaining uses across repositories.
3. Ship a codemod with the release notes.
4. Remove the old prop in the next major version, once the count is near zero ([[release-versioning-and-changelogs]]).

**What to test:** keyboard behaviour and roles per component, screenshots per variant and theme ([[snapshot-and-golden-testing]]), automated accessibility checks, and one real product built against each release candidate.

## Trade-offs
- **Build, wrap or adopt:** adopting is fastest but looks generic and follows someone else's release plan. Building fits exactly and costs a permanent team. Headless plus your own styles is a common middle way.
- **Strict or flexible:** a closed set of variants keeps consistency and pushes unusual screens to fork; escape hatches such as a class name keep teams moving and make later refactors harder.
- **One package or many:** one version is easy to reason about; a package per component allows small upgrades and invites mismatched versions.
- **Central team or federation:** a central team brings quality and becomes a queue; contributions scale if review rules are clear.

## Gotchas
- Naming tokens after their look: `text-blue` is wrong the day it turns green. Name the purpose.
- Skipping the semantic layer, so dark mode means touching every component.
- Copies of old library versions in [[micro-frontends]] load twice and conflict in global CSS. Scope styles and share one version.
- Accessible components do not make an accessible page; headings, focus order and error messages are still the product's job ([[accessibility-basics]]).
- Text that fits in English overflows in German, and layouts must mirror for right-to-left scripts ([[internationalization-and-localization]]).
- Measuring success by component count. Measure adoption, detached overrides and time to build a screen.
- Large icon or component barrels that defeat tree shaking ([[web-performance]]).

## Related
- [[accessibility-basics]] - the behaviour every shared component must get right
- [[micro-frontends]] - sharing a look between separately deployed front ends
- [[release-versioning-and-changelogs]] - versioning and deprecation of the library
- [[snapshot-and-golden-testing]] - visual regression tests
- [[platform-engineering-and-developer-platforms]] - the same product mindset for internal tooling

## References
- Design Tokens Community Group, first stable version: https://www.w3.org/community/design-tokens/2025/10/28/design-tokens-specification-reaches-first-stable-version/
- Design Tokens Technical Reports 2025.10: https://www.designtokens.org/tr/2025.10/
- Format module: https://www.w3.org/community/reports/design-tokens/CG-FINAL-format-20251028/
- Brad Frost, *Atomic Design* (2016)
