---
title: Open source licensing for developers
category: practices
tags: [licensing, open-source, gpl, agpl, apache-2.0, mit, copyleft, spdx, compliance]
use_cases:
  - "check whether we may use a GPL or AGPL library in a commercial product"
  - "choose a license for the project we are about to publish"
  - "block dependencies with unacceptable licenses in CI"
  - "a repository on GitHub has no license file, can we copy the code"
status: draft
last_verified: 2026-12-25
sources:
  - https://www.gnu.org/licenses/license-recommendations
  - https://producingoss.com/en/license-choosing.html
  - https://linuxfoundation.org/licensebestpractices
  - https://ospo.library.jhu.edu/licensing-overview/choose-a-license
---

# Open source licensing for developers

## Summary
Code without a license is not free to use: by default the author keeps all rights. Open source licenses grant those rights under conditions, which mainly depend on whether and how you distribute the software. Permissive licenses (MIT, BSD, Apache-2.0) ask for notices. Copyleft licenses (MPL, LGPL, GPL, AGPL) also ask you to share source for some or all of the combined work. Set a policy per kind of product, check it automatically, and ask a lawyer about the hard cases. This is engineering background, not legal advice.

## Key concepts
- **Permissive:** keep the copyright and license text. Apache-2.0 also has an explicit patent grant and asks you to note changed files. MIT and BSD do not mention patents.
- **File-level copyleft (MPL-2.0):** changes to the covered files stay under MPL; your own files can have any license.
- **Library copyleft (LGPL):** proprietary programs may use the library if users can replace it with a modified version. Dynamic linking makes that simplest.
- **Strong copyleft (GPL):** if you distribute a work based on it, the whole work must be offered with source under the GPL.
- **Network copyleft (AGPL-3.0):** adds a duty to offer source to users who interact with a modified version over a network.
- **Distribution is the trigger** for most duties. Running modified GPL code only on your own servers does not oblige you to publish it. Shipping an app, a device, an on-premises install or a container image does count.
- **Source-available licenses:** the source can be read, but use is restricted, for example against offering a competing service. They are not open source by the OSI definition.
- **SPDX identifier:** a standard short name such as `Apache-2.0`, or an expression such as `MIT OR Apache-2.0`. The Linux Foundation advises an identifier in every source file.
- **CLA and DCO:** a contributor agreement that grants rights to the project, or a lighter sign-off that the contributor had the right to submit the code.

## When to use / scenarios
- **Adding a dependency:** check its license together with quality and maintenance ([[software-supply-chain-security]]).
- **Publishing a library for wide use:** MIT, or Apache-2.0 if patents matter.
- **Wanting improvements to come back:** MPL for libraries, GPL or AGPL for applications.
- **Internal tools and hosted services:** most licenses are easy to satisfy; AGPL and source-available ones need a closer look.
- **When NOT to write your own license:** always. Nobody can review it cheaply, so nobody will adopt it. Do not use code licenses for documentation, data, fonts or model weights without checking that they fit.

## How it works / example
```
 dependency added -> read declared license (SPDX) -> policy for THIS product
     allowed -> notice file updated          review -> person decides, decision recorded
     denied  -> build fails                  unknown -> treated as denied until resolved
```

| How you ship | MIT, BSD, Apache | MPL | LGPL | GPL | AGPL |
|---|---|---|---|---|---|
| Internal only | fine | fine | fine | fine | usually fine |
| Hosted service | notices | fine | fine | usually fine | review |
| App or device given to users | notices | share changed files | review linking | review; whole work affected | review; whole work affected |

The table is a starting policy, not a legal conclusion. A checker must understand SPDX expressions, because `OR` lets you choose while `AND` means that all apply:

```python
import re

POLICY = {
    "saas": {"allow": {"MIT", "BSD-3-Clause", "Apache-2.0", "MPL-2.0",
                       "LGPL-3.0-only", "GPL-3.0-only"}, "review": {"AGPL-3.0-only"}},
    "mobile-app": {"allow": {"MIT", "BSD-3-Clause", "Apache-2.0"},
                   "review": {"MPL-2.0", "LGPL-3.0-only"}},
}
RANK = {"allow": 0, "review": 1, "deny": 2}

def decide(expression, product):
    """Evaluate an SPDX expression: AND binds tighter than OR, parentheses allowed."""
    tokens = re.findall(r"\(|\)|[^\s()]+", expression or "")
    policy, pos = POLICY[product], 0
    def peek():
        return tokens[pos] if pos < len(tokens) else None
    def take():
        nonlocal pos
        pos += 1
        return tokens[pos - 1]
    def term():
        if peek() is None:
            return "deny"
        token = take()
        if token == "(":
            value = either()
            if peek() != ")":
                raise ValueError(f"unbalanced parentheses in {expression!r}")
            take()
            return value
        if peek() == "WITH":                       # an exception changes the terms
            take(), take()
            return "review"
        return next((d for d in ("allow", "review") if token in policy[d]), "deny")
    def both():
        value = term()
        while peek() == "AND":
            take()
            value = max(value, term(), key=RANK.get)       # every license applies
        return value
    def either():
        value = both()
        while peek() == "OR":
            take()
            value = min(value, both(), key=RANK.get)       # you may pick the easiest
        return value
    result = either()
    if peek() is not None:
        raise ValueError(f"cannot parse {expression!r}")
    return result

assert decide("MIT", "mobile-app") == "allow"
assert decide("GPL-3.0-only", "saas") == "allow"
assert decide("GPL-3.0-only", "mobile-app") == "deny"
assert decide("GPL-3.0-only OR MIT", "mobile-app") == "allow"
assert decide("MIT AND (AGPL-3.0-only OR GPL-3.0-only)", "saas") == "allow"
assert decide("Apache-2.0 AND MPL-2.0", "mobile-app") == "review"
assert decide("", "saas") == "deny"                         # no license means no permission
print("license policy ok")
```

**Shipping checklist:** generate a software bill of materials; include license texts and notices in the app or image; keep the source of any copyleft component at the exact version shipped; record who approved each exception and why.

**Publishing checklist:** confirm that you own the code (check your employer's rules and copied snippets); add a `LICENSE` file with the unchanged text; set the SPDX identifier in the package metadata; state how contributions are licensed.

## Trade-offs
- **Permissive or copyleft for your project:** permissive maximises adoption, including closed forks; copyleft keeps derivatives open, and some companies will avoid it.
- **CLA or DCO:** a CLA makes later relicensing possible and discourages some contributors; a DCO is simple and keeps rights spread among them.
- **Strict or flexible policy:** a short allow list is easy to automate; a review path avoids blocking good software and needs somebody who answers.
- **Dual licensing:** funds development through commercial licenses, and requires rights over every contribution.

## Gotchas
- A public repository without a license gives you no right to copy, whatever its visibility.
- Declared metadata can be wrong or incomplete: vendored folders often carry other licenses. Scan files for anything you ship.
- `GPL-2.0-only` cannot be combined with `GPL-3.0-only`, and Apache-2.0 code is compatible with GPLv3 but not with GPLv2 alone.
- Transitive dependencies count as much as direct ones.
- Projects change license between versions. Rights to earlier versions normally remain; check at every upgrade.
- Minifiers strip license comments from front-end bundles. Emit a separate notice file.
- Code pasted from forums, books or assistants has an origin and terms too ([[ai-assisted-software-development]]).

## Related
- [[software-supply-chain-security]] - SBOMs and dependency policy in CI
- [[ci-cd-pipelines]] - where the check runs
- [[release-versioning-and-changelogs]] - publishing a project properly
- [[documentation-practices]] - README, contributing guide and notices

## References
- GNU, How to choose a license: https://www.gnu.org/licenses/license-recommendations
- Karl Fogel, *Producing Open Source Software*, Choosing a License: https://producingoss.com/en/license-choosing.html
- Linux Foundation, License best practices: https://linuxfoundation.org/licensebestpractices
- Johns Hopkins OSPO, Choose a license: https://ospo.library.jhu.edu/licensing-overview/choose-a-license
