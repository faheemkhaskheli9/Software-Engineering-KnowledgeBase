"""Self-test for build_index.problems: one bad fixture per validation rule.

Run:  python test_build_index.py   (stdlib only, also in CI)
"""
import tempfile
from datetime import date
from pathlib import Path

import build_index
from build_index import SECTIONS, frontmatter, md_link_errors, name_clashes, problems

FILLER = "One sentence of filler text that is long enough to pass the minimum word count check."
GOOD = """---
title: Example
category: design
tags: [a]
use_cases:
  - do a thing
status: draft
last_verified: 2026-10-10
sources:
  - https://example.com
---

# Example
""" + "".join(f"\n## {s}\n{FILLER} [[example]]\n" for s in SECTIONS)


TODAY = date(2026, 10, 10)


def bad(old, new):
    assert old in GOOD, old
    return GOOD.replace(old, new, 1)


CASES = {
    "no frontmatter": GOOD.split("---", 2)[2],
    "missing title": bad("title: Example\n", ""),
    "does not match folder": bad("category: design", "category: apis"),
    "not one of": bad("status: draft", "status: done"),
    "not a YYYY-MM-DD date": bad("last_verified: 2026-10-10", "last_verified: 2026-13-01"),
    "is in the future": bad("last_verified: 2026-10-10", "last_verified: 2026-10-20"),
    "duplicate key 'title'": bad("title: Example\n", "title: Example\ntitle: Other\n"),
    "unknown key 'verified'": bad("status: draft\n", "status: draft\nverified: 2026-10-10\n"),
    "tags must be a list": bad("tags: [a]", "tags: a, b"),
    "title must be a single value": bad("title: Example", "title: [Example]"),
    "unclosed list": bad("tags: [a]", "tags: [a"),
    "badly quoted value": bad("title: Example", 'title: "Example'),
    "unsupported YAML value": bad("title: Example", "title: |"),
    "unsupported frontmatter line": bad("  - do a thing", "    nested: thing"),
    "is not kebab-case": bad("title: Example\n", "title: Example\nid: Not An Id\n"),
    "applies_to 'new python'": bad("tags: [a]\n", "tags: [a]\napplies_to: [new python]\n"),
    "sources is empty": bad("sources:\n  - https://example.com\n", "sources:\n"),
    "use_cases is empty": bad("use_cases:\n  - do a thing\n", "use_cases: []\n"),
    "missing section ## Gotchas": bad("\n## Gotchas\n", "\n## Pitfalls\n"),
    "thin section ## Trade-offs": bad(f"## Trade-offs\n{FILLER}", "## Trade-offs\nToo short."),
    "## Related has no [[links]]": bad(f"## Related\n{FILLER} [[example]]", f"## Related\n{FILLER}"),
}

if __name__ == "__main__":
    assert problems("design/example.md", GOOD, TODAY) == [], problems("design/example.md", GOOD, TODAY)
    for expected, text in CASES.items():
        errs = problems("design/example.md", text, TODAY)
        assert any(expected in e for e in errs), f"{expected!r} not reported, got {errs}"
    print(f"build_index self-test: {len(CASES)} bad fixtures rejected, good fixture accepted")

    meta = frontmatter("""---
title: "C# and F#"  # comment
sources:
  - https://example.com/a#part  # comment
  - "Quoted: https://example.com/b #c"
tags: [plain, "one, two"]
applies_to: ["python >=3.10,<4", postgresql >=18]
---
""")
    assert meta == {"title": "C# and F#", "tags": ["plain", "one, two"],
                    "sources": ["https://example.com/a#part", "Quoted: https://example.com/b #c"],
                    "applies_to": ["python >=3.10,<4", "postgresql >=18"]}, meta
    ok = GOOD.replace("tags: [a]", 'tags: [a]\nid: old-name\napplies_to: ["python >=3.10,<4"]')
    assert problems("design/example.md", ok, TODAY) == []
    assert name_clashes([("a/x.md", "x", "x"), ("b/y.md", "y", "old-y")]) == []
    assert len(name_clashes([("a/x.md", "x", "x"), ("b/x.md", "x", "x")])) == 1       # duplicate stem
    assert len(name_clashes([("a/x.md", "x", "x"), ("b/y.md", "y", "x")])) == 1       # id reuses a stem
    print("build_index self-test: '#', quoting, ids and duplicate names handled")

    with tempfile.TemporaryDirectory() as tmp:  # relative Markdown links and anchors
        (Path(tmp) / "data").mkdir()
        (Path(tmp) / "data" / "foo.md").write_text("# Foo\n\n## Write-ahead log (WAL)\n", encoding="utf-8")
        page = Path(tmp) / "README.md"
        ok = "[a](data/foo.md) [b](data/foo.md#write-ahead-log-wal) [c](#top) [d](https://x.org/y.md)"
        assert md_link_errors(page, f"# Top\n{ok}\n") == [], md_link_errors(page, f"# Top\n{ok}\n")
        broken = "[a](data/bar.md) [b](data/foo.md#nope) [c](#missing) `[d](skipped.md)`"
        errs = md_link_errors(page, f"# Top\n{broken}\n")
        assert errs == ["data/bar.md (no such file)", "data/foo.md#nope (no such anchor)",
                        "#missing (no such anchor)"], errs
    print("build_index self-test: broken relative links and anchors rejected")

    assert build_index.cell("read | write") == "read \\| write"  # a '|' must not split an INDEX.md row
    with tempfile.TemporaryDirectory() as tmp:  # docs under webapp/ and docs/ are not topics
        for folder in ("design", "webapp", "docs"):
            (Path(tmp) / folder).mkdir()
            (Path(tmp) / folder / "page.md").write_text("x", encoding="utf-8")
        found = [p.relative_to(tmp).as_posix() for p in build_index.topic_files(Path(tmp))]
        assert found == ["design/page.md"], found
    print("build_index self-test: table cells escaped, webapp/ and docs/ skipped")
