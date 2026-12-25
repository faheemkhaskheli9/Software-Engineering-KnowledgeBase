---
title: Compilers, interpreters and JITs
category: fundamentals
tags: [compiler, interpreter, jit, parsing, lexer, ast, bytecode, dsl, garbage-collection, aot]
use_cases:
  - "let users write formulas or rules in our product without running eval on their input"
  - "choose between ahead-of-time compilation, a JIT and plain interpretation for a service"
  - "explain why a JVM service is slow for the first minutes after each deploy"
  - "write a parser for a small query or configuration language"
  - "understand what bytecode, an AST and an intermediate representation are"
status: draft
last_verified: 2026-12-25
sources:
  - "Crafting Interpreters (Robert Nystrom), 2021"
  - "Compilers: Principles, Techniques, and Tools (Aho, Lam, Sethi, Ullman), 2nd ed., 2006"
  - https://peps.python.org/pep-0744/
  - https://peps.python.org/pep-0836/
  - https://lwn.net/Articles/1102102/
---

# Compilers, interpreters and JITs

## Summary
A language implementation turns text into behaviour through the same first steps: split the text into tokens, build a syntax tree, check it. After that it either walks the tree, runs compact bytecode, or produces machine code, before the program starts (ahead of time) or while it runs (just in time). Most engineers never write a general-purpose compiler, but many end up needing a safe formula language, reading a query plan, or explaining warm-up latency, and the same small set of ideas covers all three.

## Key concepts
- **Lexer (scanner):** characters to tokens, such as `NUMBER 12` or `PLUS`.
- **Parser:** tokens to an **abstract syntax tree (AST)** that reflects precedence and nesting. Recursive descent and Pratt parsing are the practical hand-written methods; parser generators work from a grammar.
- **Semantic analysis:** name resolution, type checks, scope rules. Errors found here cost the user nothing at run time.
- **Intermediate representation (IR):** a simpler form between source and target, where optimisations happen. LLVM IR and JVM bytecode let many languages share one back end.
- **Tree-walking interpreter:** evaluates AST nodes directly. Simplest to write, slowest to run.
- **Bytecode virtual machine:** compiles the tree to compact instructions and runs them in a loop. CPython works this way.
- **Ahead-of-time (AOT):** machine code is produced at build time (C, Rust, Go). Fast start, and no run-time profile unless you feed one back in.
- **Just-in-time (JIT):** starts by interpreting, then compiles hot code using observed types and branches. If an assumption breaks, it **deoptimises** back to slower code.
- **Tiers:** quick, light compilation first and expensive optimisation only for the hottest functions.
- **Runtime:** garbage collector, scheduler, standard library: often a larger performance factor than the choice of compiler.

## When to use / scenarios
- **User-defined formulas, filters, alert rules or pricing logic:** a small expression language with an allow-list of names and operators. Evaluate the tree; do not hand the text to `eval`.
- **Long-running server with stable hot paths:** a JIT pays back its warm-up.
- **Command-line tools, short functions, scale-to-zero services:** AOT or snapshot-based start-up, because the process may end before a JIT has warmed up ([[serverless-architecture]]).
- **Untrusted plug-ins that need loops and speed:** compile to a sandboxed target such as [[webassembly]] rather than inventing a virtual machine.
- **When NOT to build a language:** if JSON or YAML with a handful of operators is enough, or an existing embedded language or expression library fits. Every language you create needs documentation, error messages, editor support and versioning for as long as users have saved programs.

## How it works / example
```
source text -> tokens -> AST -> checks -> IR/bytecode -> interpret
                                             |              | hot?
                                             v              v
                                      AOT machine code   JIT machine code
                                                            | assumption broken
                                                            +--> back to interpreter
```

A complete, safe formula language: lexer, Pratt parser, compiler to stack bytecode and a virtual machine. Unknown names fail at compile time, before any row is processed.

```python
import operator as op, re

TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?)|([A-Za-z_]\w*)|([-+*/()<>]))")
POWER = {"<": 1, ">": 1, "+": 2, "-": 2, "*": 3, "/": 3}
OPS = {"+": op.add, "-": op.sub, "*": op.mul, "/": op.truediv, "<": op.lt, ">": op.gt}

def lex(text):
    pos, out, text = 0, [], text.rstrip()
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m:
            raise SyntaxError(f"unexpected {text[pos]!r} at {pos}")
        num, name, sym = m.groups()
        out.append(("num", float(num)) if num else ("name", name) if name else (sym, sym))
        pos = m.end()
    return out + [("end", None)]

def parse(tokens):
    i = 0
    def take():
        nonlocal i
        i += 1
        return tokens[i - 1]
    def expr(min_power):
        kind, val = take()
        if kind in ("num", "name"):
            left = (kind, val)
        elif kind == "(":
            left = expr(0)
            if take()[0] != ")":
                raise SyntaxError("missing )")
        elif kind == "-":
            left = ("-", ("num", 0.0), expr(4))
        else:
            raise SyntaxError(f"unexpected {kind}")
        while POWER.get(tokens[i][0], 0) > min_power:     # left associative
            o = take()[0]
            left = (o, left, expr(POWER[o]))
        return left
    tree = expr(0)
    if tokens[i][0] != "end":
        raise SyntaxError(f"trailing input: {tokens[i][0]}")
    return tree

def compile_(tree, allowed):
    if tree[0] == "num":
        return [("push", tree[1])]
    if tree[0] == "name":
        if tree[1] not in allowed:
            raise NameError(tree[1])
        return [("load", tree[1])]
    return compile_(tree[1], allowed) + compile_(tree[2], allowed) + [("op", tree[0])]

def run(code, env):
    stack = []
    for instr, arg in code:
        if instr == "op":
            b, a = stack.pop(), stack.pop()
            stack.append(OPS[arg](a, b))
        else:
            stack.append(arg if instr == "push" else env[arg])
    return stack.pop()

code = compile_(parse(lex("(price - cost) * qty > 100")), {"price", "cost", "qty"})
print(code)
assert run(code, {"price": 30, "cost": 18, "qty": 10}) is True
assert run(compile_(parse(lex("10 - 4 - 3 * -2")), set()), {}) == 12
for bad in ("price +", "__import__", "2 ; 3"):
    try:
        compile_(parse(lex(bad)), {"price"})
        raise AssertionError(bad)
    except (SyntaxError, NameError) as e:
        print(type(e).__name__, e)
```

The compiled form can be cached and applied to a million rows without parsing again. The language is safe because it has no loops, attribute access or function calls; add each of those only with a limit on steps, time and memory.

**CPython as a real case.** It compiles to bytecode, and since 3.11 specialises instructions for the types it sees. An experimental JIT (PEP 744) has shipped since 3.13, off by default. In 2026 its future became uncertain: PEP 836, a proposal about the JIT's path forward, was withdrawn in October 2026, and LWN reported that removal from the main branch was expected. Check the current state before planning around it.

## Trade-offs
- **Interpreter:** instant start, portable, easy to debug; every operation pays dispatch overhead.
- **AOT:** predictable speed and start-up, no compiler in production; one build per target platform, and long builds for large optimised programs.
- **JIT:** can beat static code by using live profiles; costs warm-up time, memory for generated code, and variable latency. Memory that is both written and executed also widens the attack surface.
- **Hand-written parser or generator:** hand-written gives the best error messages and no build step; a generator keeps the grammar reviewable and rejects ambiguity.

## Gotchas
- Benchmarking a JIT without a warm-up phase measures the interpreter ([[profiling-and-benchmarking]]).
- Rolling every instance at once restarts all of them cold. Warm up before the readiness check passes ([[health-checks-and-graceful-shutdown]]).
- Python's `eval` with an emptied `__builtins__` is not a sandbox: attribute access can reach other classes.
- Recursive parsers overflow the stack on hostile nesting. Limit depth and input length.
- Building the language by string substitution brings injection straight back ([[owasp-top-10]]).
- Saved user programs are an API. Store a language version with each one.

## Related
- [[profiling-and-benchmarking]] - measuring warm code and finding hot paths
- [[regular-expressions]] - the usual tool for the lexer, not for nested syntax
- [[webassembly]] - a portable compile target with a sandbox
- [[static-analysis-and-type-checking]] - the compiler's front end used to find bugs
- [[query-optimization-and-explain]] - a database is also a compiler: SQL to plan to execution

## References
- Robert Nystrom, *Crafting Interpreters* (2021)
- Aho, Lam, Sethi, Ullman, *Compilers: Principles, Techniques, and Tools*, 2nd ed.
- PEP 744, JIT Compilation: https://peps.python.org/pep-0744/
- PEP 836 (withdrawn): https://peps.python.org/pep-0836/
- LWN on the CPython JIT: https://lwn.net/Articles/1102102/
