"""Regenerate INDEX.md and llms.txt from the frontmatter of every topic file.

Run after adding or editing a topic:  python build_index.py
Stdlib only; parses a strict YAML subset, see frontmatter().
Fails on invalid frontmatter (syntax outside the subset, duplicate or unknown
keys, wrong field types, missing keys, category not the folder, unknown status,
an undated or future last_verified, empty sources/use_cases, a malformed
applies_to entry), two topics sharing a name or id, a missing template
section, a thin section (under MIN_WORDS words, or a ## Related with no
[[links]]), a broken [[link]] (topics and glossary.md), or a relative
Markdown link in any .md file whose target file or #anchor does not exist;
warns on orphan topics and on topics whose last_verified is older than STALE_DAYS;
prints info lines for topics only one other topic links to and for the
number of topics no glossary.md term links to.
"""
import re
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).parent
GLOSSARY = "glossary.md"  # not a topic, but its [[links]] are checked
SKIP = {"README.md", "AGENTS.md", "CLAUDE.md", "INDEX.md", "ROADMAP.md", "_template.md", GLOSSARY}
SKIP_DIRS = ("webapp/", "docs/")  # tooling and its docs, not topics (their relative links are still checked)
STALE_DAYS = {"reliability": 90, "security": 90}  # cite versions and limits that move fast
DEFAULT_STALE_DAYS = 180
STATUSES = ("draft", "stable", "needs-review")
SECTIONS = ("Summary", "Key concepts", "When to use / scenarios", "How it works / example",
            "Trade-offs", "Gotchas", "Related", "References")  # as in _template.md
FIELDS = {"id": str, "title": str, "category": str, "status": str, "last_verified": str,
          "tags": list, "use_cases": list, "sources": list, "applies_to": list}
# technology name, then comma-separated constraints in that ecosystem's own version syntax
APPLIES_TO = r"[a-z][a-z0-9.+-]* (?:[<>=~^!]=?|~=)[0-9][\w.+-]*(?:,(?:[<>=~^!]=?|~=)[0-9][\w.+-]*)*"
MIN_WORDS = 15  # per section; words, not lines, since a Summary is often one long line


def strip_code(text):
    return re.sub(r"`[^`\n]*`", "", re.sub(r"```.*?```", "", text, flags=re.S))


def links(text):
    """[[wiki-links]] in prose; code is stripped so `[[1, 2]]` lists don't count."""
    return [l.strip() for l in re.findall(r"\[\[([^\]|#]+)", strip_code(text))]


def slugs(text):
    """[(line index, level, title, GitHub anchor)] for every heading outside code blocks."""
    seen, out, fence = Counter(), [], None
    for n, line in enumerate(text.replace("\r\n", "\n").split("\n")):
        mark = re.match(r" {0,3}(```+|~~~+)", line)
        if mark and fence is None:
            fence = mark.group(1)
        elif mark and mark.group(1).startswith(fence) and line.strip() == mark.group(1):
            fence = None
        head = fence is None and re.match(r"(#{1,6})[ \t]+(.+?)[ \t#]*$", line)
        if head:
            title = head.group(2)
            slug = re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
            out.append((n, len(head.group(1)), title, f"{slug}-{seen[slug]}" if seen[slug] else slug))
            seen[slug] += 1
    return out


def anchors(text):
    """GitHub-style heading anchors: lowercase, punctuation dropped, spaces to '-', -1 on repeats."""
    return {anchor for _, _, _, anchor in slugs(text)}


def md_link_errors(path, text):
    """Relative Markdown links in prose ([x](../a.md#b), [x](#b)) whose file or anchor is missing."""
    errs = []
    for target in re.findall(r"\]\(<?([^)\s>]+)", strip_code(text)):
        if re.match(r"[a-z][a-z0-9+.-]*:", target, re.I):  # http:, mailto:, ...
            continue
        file, _, anchor = target.partition("#")
        file = file.split("?")[0]
        dest = path.parent / file
        if file and not dest.exists():
            errs.append(f"{target} (no such file)")
        elif anchor and (not file or dest.suffix == ".md") and anchor not in anchors(
                dest.read_text(encoding="utf-8") if file else text):
            errs.append(f"{target} (no such anchor)")
    return errs


def scalar(raw):
    """One YAML scalar: '#' starts a comment only after a space and outside quotes."""
    raw = raw.strip()
    if raw[:1] in ("'", '"'):
        m = re.fullmatch(r"""("(?:[^"\\]|\\.)*"|'(?:[^']|'')*')(?:\s+#.*)?""", raw)
        if not m:
            raise ValueError(f"badly quoted value {raw!r}")
        body = m.group(1)[1:-1]
        return body.replace("''", "'") if raw[0] == "'" else re.sub(r'\\(["\\])', r"\1", body)
    if raw[:1] in tuple("{[&*!|>%@`"):
        raise ValueError(f"unsupported YAML value {raw!r}, quote it")
    return re.split(r"(?:^|\s+)#", raw, maxsplit=1)[0].strip()


def inline_list(raw):
    """[a, "b, c"] with an optional trailing comment."""
    m = re.fullmatch(r"\[(.*)\](?:\s+#.*)?", raw)
    if not m:
        raise ValueError(f"unclosed list {raw!r}")
    items = re.findall(r"""\s*("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^,]+?)\s*(?:,|$)""", m.group(1))
    return [v for v in map(scalar, items) if v]


def frontmatter(text):
    """The frontmatter as {key: str or list of str}, or None if there is none.

    Supported YAML subset: `key: scalar`, `key: [a, b]` and `key:` followed by
    `  - item` lines; plain, single- or double-quoted scalars; `# comments`.
    Raises ValueError on anything else, duplicate keys included, so that a
    typo is an error instead of silently lost data.
    """
    m = re.match(r"---\n(.*?)\n---(?:\n|\Z)", text.replace("\r\n", "\n"), re.S)
    if not m:
        return None
    meta, key = {}, None
    for line in m.group(1).split("\n"):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        item = re.fullmatch(r"  - (.*)", line)
        pair = re.fullmatch(r"([a-z_]+):(?:\s+(.*))?", line)
        if item and key and isinstance(meta[key], list):
            meta[key].append(scalar(item.group(1)))
        elif pair:
            key, raw = pair.group(1), (pair.group(2) or "").strip()
            if key in meta:
                raise ValueError(f"duplicate key {key!r}")
            if raw.startswith("["):
                meta[key], key = inline_list(raw), None
            elif scalar(raw):
                meta[key], key = scalar(raw), None
            else:
                meta[key] = []
        else:
            raise ValueError(f"unsupported frontmatter line {line!r}")
    return meta


def cell(text):
    """Text safe inside a Markdown table cell: a literal '|' would start a new column."""
    return text.replace("|", "\\|")


def summary_line(text):
    """First sentence of the ## Summary section, for llms.txt."""
    m = re.search(r"^## Summary\n+(.+?)(?:\n\n|\n#|\Z)", text.replace("\r\n", "\n"), re.S | re.M)
    if not m:
        return ""
    return re.split(r"(?<=[.!?])\s", " ".join(m.group(1).split()), maxsplit=1)[0]


def parse_date(text):
    """A strict YYYY-MM-DD date, or None."""
    try:
        return date.fromisoformat(text) if re.fullmatch(r"\d{4}-\d\d-\d\d", text) else None
    except ValueError:
        return None


def type_errors(meta):
    """Fields that are unknown, or a list where a string is needed and vice versa."""
    errs = [f"unknown key {k!r}" for k in meta if k not in FIELDS]
    errs += [f"{k} must be a {'list' if FIELDS[k] is list else 'single value'}"
             for k, v in meta.items() if k in FIELDS and v != [] and not isinstance(v, FIELDS[k])]
    return errs


def problems(rel, text, today=None):
    """Frontmatter and template-section errors for one topic file; [] if it is valid."""
    try:
        meta = frontmatter(text)
    except ValueError as e:
        return [f"frontmatter: {e}"]
    if not meta:
        return ["no frontmatter"]
    errs = type_errors(meta)
    if errs:
        return errs
    errs = [f"missing {k}" for k in ("title", "category", "status", "last_verified") if not meta.get(k)]
    folder = rel.split("/")[0]
    if meta.get("category") and meta["category"] != folder:
        errs.append(f"category {meta['category']!r} does not match folder {folder!r}")
    if meta.get("status") and meta["status"] not in STATUSES:
        errs.append(f"status {meta['status']!r} not one of {', '.join(STATUSES)}")
    if meta.get("last_verified"):
        verified = parse_date(meta["last_verified"])
        if verified is None:
            errs.append(f"last_verified {meta['last_verified']!r} is not a YYYY-MM-DD date")
        elif verified > (today or date.today()) + timedelta(days=1):  # a day of slack for time zones
            errs.append(f"last_verified {meta['last_verified']} is in the future")
    if "id" in meta and not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", meta["id"]):
        errs.append(f"id {meta['id']!r} is not kebab-case")
    errs += [f"applies_to {a!r} is not '<technology> <constraint>', e.g. 'postgresql >=18'"
             for a in meta.get("applies_to", []) if not re.fullmatch(APPLIES_TO, a)]
    errs += [f"{k} is empty" for k in ("sources", "use_cases") if not meta.get(k)]
    prose = re.sub(r"```.*?```", "", text.replace("\r\n", "\n"), flags=re.S)
    errs += [f"missing section ## {s}" for s in SECTIONS
             if not re.search(rf"^## {re.escape(s)}[ \t]*$", prose, re.M)]
    # Section bodies, code kept as content but with its '#' lines unable to start a heading.
    body = re.sub(r"```.*?```", lambda m: m.group().replace("\n#", "\n "), text.replace("\r\n", "\n"), flags=re.S)
    parts = re.split(r"^## (.+?)[ \t]*$", body, flags=re.M)
    sections = dict(zip(parts[1::2], parts[2::2]))
    errs += [f"thin section ## {s} (under {MIN_WORDS} words)" for s in SECTIONS
             if s in sections and len(sections[s].split()) < MIN_WORDS]
    if "Related" in sections and not links(sections["Related"]):
        errs.append("## Related has no [[links]]")
    return errs


def stale_days(category, verified, today):
    """Days past the category's threshold, or None if fresh/undated."""
    try:
        age = (today - date.fromisoformat(verified)).days
    except (TypeError, ValueError):
        return None
    limit = STALE_DAYS.get(category, DEFAULT_STALE_DAYS)
    return age - limit if age > limit else None


def topic_files(root=ROOT):
    """Every topic file, sorted: Markdown one folder deep in a non-hidden directory."""
    return [p for p in sorted(root.rglob("*.md"))
            if p.name not in SKIP and not p.relative_to(root).as_posix().startswith((".", *SKIP_DIRS))]


def name_clashes(topics):
    """Errors for [(rel, stem, id)] where a [[link]] name could mean two files."""
    owners = {}
    for rel, stem, topic_id in topics:
        for name in {stem, topic_id}:
            owners.setdefault(name, []).append(rel)
    return [f"{' and '.join(rels)}: both answer to [[{name}]]" for name, rels in sorted(owners.items()) if len(rels) > 1]


def build(today=None):
    today = today or date.today()
    groups, bad, stale, out_links, llms, names = {}, [], [], {}, {}, []
    for path in topic_files():
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8")
        out_links[path.stem] = (rel, links(text))
        errs = problems(rel, text, today)
        if errs:
            bad += [f"{rel}: {e}" for e in errs]
            continue
        meta = frontmatter(text)
        names.append((rel, path.stem, meta.get("id", path.stem)))
        cat = meta.get("category", rel.split("/")[0])
        verified = meta.get("last_verified", "?")
        uses = meta.get("use_cases", [])
        groups.setdefault(cat, []).append(
            f"| [{cell(meta['title'])}]({rel}) | {cat} "
            f"| {cell(', '.join(meta.get('tags', [])))} | {cell('; '.join(uses[:3]))} "
            f"| {meta.get('status', '?')} | {verified} |"
        )
        llms.setdefault(cat, []).append(f"- [{meta['title']}]({rel}): {summary_line(text)}".rstrip(": "))
        over = stale_days(cat, verified, today)
        if over is not None:
            stale.append(f"{rel} (last_verified {verified}, {over} days past the limit)")

    total = sum(len(r) for r in groups.values())
    out = [
        "# Index",
        "",
        "Generated by `python build_index.py` - do not edit by hand.",
        f"{total} topics. Match your task against Tags / Use when, then read the full file.",
        "Terms: [glossary.md](glossary.md).",
        "",
        " | ".join(f"[{c} ({len(groups[c])})](#{c})" for c in sorted(groups)),
        "",
    ]
    for cat in sorted(groups):
        out += [
            f"## {cat}",
            "",
            f"{len(groups[cat])} topics.",
            "",
            "| Topic | Category | Tags | Use when | Status | Verified |",
            "|---|---|---|---|---|---|",
            *groups[cat],
            "",
        ]
    (ROOT / "INDEX.md").write_text("\n".join(out), encoding="utf-8", newline="\n")

    txt = [
        "# Software Engineering Knowledge Base",
        "",
        "> Reference on software engineering and system design for people and AI coding agents.",
        "> One topic per Markdown file; INDEX.md has tags and use cases, glossary.md defines terms.",
        "",
    ]
    for cat in sorted(llms):
        txt += [f"## {cat}", "", *llms[cat], ""]
    txt += ["## Optional", "", "- [Glossary](glossary.md): terms linked to the topic that explains each", ""]
    (ROOT / "llms.txt").write_text("\n".join(txt), encoding="utf-8", newline="\n")

    bad += name_clashes(names)
    stem_of = {topic_id: stem for _, stem, topic_id in names}  # a renamed topic keeps its old name as id
    out_links = {stem: (rel, [stem_of.get(l, l) for l in ls]) for stem, (rel, ls) in out_links.items()}
    broken = [f"{rel} -> [[{l}]]" for rel, ls in out_links.values() for l in ls if l not in out_links]
    gloss = ROOT / GLOSSARY
    glossed = {stem_of.get(l, l) for l in links(gloss.read_text(encoding="utf-8"))} if gloss.exists() else set()
    broken += [f"{GLOSSARY} -> [[{l}]]" for l in sorted(glossed) if l not in out_links]
    unglossed = sum(stem not in glossed for stem in out_links)
    for path in sorted(ROOT.rglob("*.md")):  # every Markdown file, generated INDEX.md included
        rel = path.relative_to(ROOT).as_posix()
        if not rel.startswith("."):
            broken += [f"{rel} -> {e}" for e in md_link_errors(path, path.read_text(encoding="utf-8"))]
    inbound = Counter(l for stem, (_, ls) in out_links.items() for l in set(ls) if l != stem)
    orphans = sorted(rel for stem, (rel, _) in out_links.items() if not inbound[stem])
    weak = sorted(rel for stem, (rel, _) in out_links.items() if inbound[stem] == 1)
    return total, bad, broken, orphans, stale, weak, unglossed


if __name__ == "__main__":
    total, bad, broken, orphans, stale, weak, unglossed = build()
    print(f"indexed {total} topics")
    print(f"info: {unglossed} topic(s) have no {GLOSSARY} term linking to them")
    if orphans:
        print(f"warning: {len(orphans)} topic(s) no other topic links to: {orphans}")
    if weak:
        print(f"info: {len(weak)} topic(s) only one other topic links to: {weak}")
    if stale:
        print(f"warning: {len(stale)} topic(s) due for re-verification:")
        print("\n".join(f"  {s}" for s in stale))
    if bad or broken:
        raise SystemExit("\n".join(["invalid topics:", *(f"  {b}" for b in bad),
                                    "broken links:", *(f"  {b}" for b in broken)]))
