---
title: Regular expressions and catastrophic backtracking
category: fundamentals
tags: [regex, regular-expressions, redos, backtracking, parsing, input-validation, re2, automata]
use_cases:
  - "one request with a strange string pins a CPU core inside a regex match"
  - "validate user input with a pattern without opening a denial-of-service hole"
  - "let customers supply their own search patterns safely"
  - "decide whether a regex or a real parser fits this text format"
  - "a validation pattern accepts a value with a trailing newline or extra text"
status: draft
last_verified: 2026-12-25
sources:
  - https://owasp.org/www-community/attacks/Regular_expression_Denial_of_Service_-_ReDoS
  - https://opensource.googleblog.com/2010/03/re2-principled-approach-to-regular.html
  - https://docs.python.org/3.11/library/re.html
  - https://arxiv.org/html/2406.11618v4
  - "Mastering Regular Expressions (Jeffrey Friedl), 3rd ed., 2006"
---

# Regular expressions and catastrophic backtracking

## Summary
A regular expression describes a set of strings, and is the right tool for flat, token-like text: identifiers, dates, log fields. Two mistakes cause most of the damage. The first is using it for nested formats such as HTML, JSON or source code. The second is running a pattern with ambiguous repetition on untrusted input in a backtracking engine, where one short string can take exponential time and stop a server (ReDoS). Bound the input, remove the ambiguity, or use an engine that guarantees linear time.

## Key concepts
- **Backtracking engine** (Python `re`, Java, .NET default, PCRE, JavaScript): tries one alternative, and returns to try others on failure. It supports backreferences and lookaround, and its worst case is exponential.
- **Automaton engine** (RE2, Go `regexp`, Rust `regex`): tracks all possible states at once, in time linear in the input for a given pattern. It does not support backreferences or lookaround, because those break the guarantee.
- **Catastrophic backtracking:** a repeated part can match the same text in many ways, and the overall match then fails, so the engine tries all of them. Typical shapes are `(a+)+$`, `(a|a)*$` and `(\w+\s?)*$`.
- **Greedy, lazy, possessive:** `.*` takes as much as possible, `.*?` as little as possible, `.*+` as much as possible and never gives any back.
- **Atomic group `(?>...)`:** once matched, its internal choices are discarded. Python has both atomic groups and possessive quantifiers since 3.11.
- **Anchors:** `^` and `$` depend on flags, and `$` also matches before a final newline in Python. For validation use `fullmatch`.
- **Regular languages cannot count:** balanced brackets need a stack, which means a parser ([[compilers-and-interpreters]]).

## When to use / scenarios
- **Good fit:** splitting log lines, checking an identifier's shape, search and replace in an editor, tokenising inside a lexer.
- **Patterns or text from users:** a linear-time engine, plus limits on pattern size and input length.
- **A service that must stay on a backtracking engine:** cap input length before matching, add a match timeout where the engine offers one, and test patterns with failing inputs.
- **When NOT to use one:** HTML, XML, JSON, CSV with quoting, SQL, URLs. Use the library for that format. Email addresses: check for an `@` and send a confirmation message.
- **Also skip it** when a plain string operation will do: `startswith`, `in` and `split` are clearer and faster.

## How it works / example
Why it explodes: on `aaaa!`, the pattern `(a+)+$` can divide four `a`s between the inner and outer loop in 2^3 = 8 ways. All fail at `!`, and all are tried. Each additional `a` doubles the work.

```python
import re, time

def cost(pattern, text):
    t = time.perf_counter()
    result = re.fullmatch(pattern, text)
    return time.perf_counter() - t, bool(result)

bad = r"(a+)+"
for n in (16, 18, 20):
    secs, ok = cost(bad, "a" * n + "!")
    print(f"n={n}: {secs * 1000:8.2f} ms")            # about 4x for every 2 characters

good = r"a+"                                          # same language, no ambiguity
secs, ok = cost(good, "a" * 100_000 + "!")
assert not ok and secs < 1.0
assert all(bool(re.fullmatch(bad, s)) == bool(re.fullmatch(good, s))
           for s in ("", "a", "aaa", "ab"))
```

A more realistic case is a list of words separated by spaces. Making the separator mandatory between words leaves exactly one way to match any input:

```python
import re, time

risky = re.compile(r"(\w+\s?)*")                      # do not run on long failing input
safe = re.compile(r"\w+(?:\s\w+)*\s?")                # "unrolled": separator is required
attack = "a" * 50_000 + "!"
t = time.perf_counter()
assert safe.fullmatch(attack) is None
assert time.perf_counter() - t < 1.0
for s in ("one", "one two", "one two "):
    assert risky.fullmatch(s) and safe.fullmatch(s)

# $ is not "end of input"
assert re.match(r"^\d+$", "42\n")                     # accepted: surprise
assert not re.fullmatch(r"\d+", "42\n")               # rejected
assert re.fullmatch(r"\d+", "\u0664\u0662")           # Arabic-Indic digits are \d too
assert not re.fullmatch(r"\d+", "\u0664\u0662", re.ASCII)

# readable patterns: verbose mode and named groups
LOG = re.compile(r"""
    (?P<ip>\S+)\s+\S+\s+\S+\s+
    \[(?P<ts>[^\]]+)\]\s+
    "(?P<method>[A-Z]+)\s(?P<path>[^\s"]+)[^"]*"\s+
    (?P<status>\d{3})""", re.X)
m = LOG.match('10.0.0.7 - - [25/Dec/2026:10:00:00 +0000] "GET /a?b=1 HTTP/1.1" 200 512')
assert m["path"] == "/a?b=1" and m["status"] == "200"
```

Review checklist for a pattern that sees untrusted text:
1. Is there a repeat inside a repeat, or alternatives that can start with the same character inside a repeat?
2. Can a negated class (`[^"]*`) replace `.*`? It cannot run past the delimiter.
3. Is the input length limited before the match?
4. Is there a test with a long, *almost* matching string?

## Trade-offs
- **Backtracking or linear-time engine:** more features and wider compatibility, against a guarantee. For patterns you did not write, take the guarantee.
- **Possessive and atomic constructs:** remove backtracking cheaply, but may change what matches; `a*+a` never matches.
- **One big pattern or several steps:** a single expression is compact, while a split plus three small checks gives better error messages and is easier to review.
- **Lazy quantifiers:** often used as a performance fix, but they only change the order of attempts, not the worst case.

## Gotchas
- A timeout in the web server does not help if the regex holds the thread or, in CPython, the interpreter lock during the match.
- Vulnerable patterns also hide in dependencies: validators, user-agent parsers and Markdown libraries. Scan for them ([[software-supply-chain-security]]).
- Patterns differ between engines. Validating in JavaScript and again in Python may give two answers.
- Forgetting a raw string: `"\b"` is a backspace, `r"\b"` a word boundary.
- `.` does not match a newline unless DOTALL is set, which lets multi-line input slip through filters.
- Unescaped user text inside a pattern is injection. Use `re.escape`.
- Blocking bad input by pattern is weak protection against SQL or script injection. Use parameters and output encoding ([[owasp-top-10]]).

## Related
- [[strings-and-text-encoding]] - what a "character" is before you match it
- [[compilers-and-interpreters]] - parsers for nested syntax
- [[algorithm-patterns]] - where exponential search comes from
- [[property-based-and-fuzz-testing]] - generating the almost-matching inputs
- [[api-security]] - input limits that bound the damage

## References
- OWASP, Regular expression Denial of Service: https://owasp.org/www-community/attacks/Regular_expression_Denial_of_Service_-_ReDoS
- Google Open Source, RE2: https://opensource.googleblog.com/2010/03/re2-principled-approach-to-regular.html
- Python `re`: https://docs.python.org/3.11/library/re.html
- Survey of ReDoS research: https://arxiv.org/html/2406.11618v4
