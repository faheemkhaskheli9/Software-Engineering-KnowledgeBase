"""Check the Python code in topic files, so "minimal and runnable" is tested.

Usage:  python check_code.py [topic.md ...]   (default: every topic)
Every ```python block must compile. A topic's runnable blocks are then joined
and run as one script in a temp dir, with a timeout. A block whose info string
is ```python fragment is only compiled (use it for snippets that need a server,
network or surrounding code). Topics importing a package that is not installed
are compiled but not run; CI installs requirements-check.txt so most third-party
topics run there. Stdlib only; exits 1 on any failure.

Results: PASS (ran to exit 0), COMPILED (fragments only, never ran), SKIP (a
dependency is missing, never ran), FAIL. Line numbers in failures are lines of
the Markdown file.

NOT A SANDBOX. Topic code gets a clean environment (no inherited tokens), an
empty temp dir and CPU/memory/file-size limits (POSIX), but it can still read
your files and use the network. For topics you have not read, use the container
that CI uses; the command is in AGENTS.md.
"""
import ast
import importlib.util
import os
import re
import signal
import site
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from build_index import ROOT, topic_files

TIMEOUT = 60
MEMORY = 4 * 2**30  # address space; generous because threads and numpy reserve far more than they use
FILE_SIZE = 256 * 2**20
SAFE_ENV = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "LANG", "LC_ALL", "TZ")  # everything else is withheld
BLOCK = re.compile(r"^```python([^\n]*)\n(.*?)^```", re.S | re.M)

# The child runs with -I, which ignores per-user packages: do not count them as installed here either.
sys.path[:] = [p for p in sys.path if p != site.getusersitepackages()]


def blocks(path):
    """[(is_fragment, code, first line in the file)] for every ```python block."""
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return [("fragment" in m[1].split(), m[2], text.count("\n", 0, m.start(2)) + 1) for m in BLOCK.finditer(text)]


def join(found):
    """The runnable blocks as one script in which every line keeps its Markdown line number."""
    script = ""
    for fragment, code, line in found:
        if not fragment:
            script += "\n" * (line - 1 - script.count("\n")) + code
    # Python wants `from __future__` imports first: move them to line 1, which is frontmatter in a topic.
    future = re.findall(r"^from __future__ import (.+)$", script, re.M)
    if future:
        script = f"from __future__ import {', '.join(future)}" + re.sub(r"^from __future__ import .+$", "", script, flags=re.M)
    return script


def limits():
    """Resource caps for the child process (POSIX only)."""
    import resource
    for what, cap in ((resource.RLIMIT_CPU, TIMEOUT), (resource.RLIMIT_AS, MEMORY),
                      (resource.RLIMIT_FSIZE, FILE_SIZE), (resource.RLIMIT_CORE, 0)):
        hard = resource.getrlimit(what)[1]
        cap = cap if hard == resource.RLIM_INFINITY else min(cap, hard)
        resource.setrlimit(what, (cap, cap))


def imports(code):
    names = set()
    for node in ast.walk(ast.parse(code)):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def run(script, timeout=TIMEOUT):
    """Run a script isolated from the caller's environment; (exit code or None on timeout, stderr)."""
    with tempfile.TemporaryDirectory() as tmp:
        env = {k: v for k, v in os.environ.items() if k in SAFE_ENV}
        env |= {"HOME": tmp, "PYTHONIOENCODING": "utf-8"}
        # a real file, not -c: multiprocessing's spawn start method re-imports __main__
        Path(tmp, "topic_code.py").write_text(script, encoding="utf-8")
        posix = {"preexec_fn": limits, "start_new_session": True} if os.name == "posix" else {}
        with subprocess.Popen([sys.executable, "-I", "topic_code.py"], cwd=tmp, env=env, text=True, encoding="utf-8",
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                              **posix) as p:
            try:
                err = p.communicate(timeout=timeout)[1]
                return p.returncode, err
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL) if posix else p.kill()  # children too
                return None, ""


def check(path):
    """Return (status, detail): status is pass, compiled, skip, none or fail."""
    found = blocks(path)
    if not found:
        return "none", "no python code"
    for i, (_, code, line) in enumerate(found, 1):
        try:
            compile("\n" * (line - 1) + code, path.name, "exec")
        except SyntaxError as e:
            return "fail", f"block {i} (line {line}) does not compile: {e}"
    script = join(found)
    if not script.strip():
        return "compiled", f"{len(found)} fragment(s), not run"
    extra = {m for m in imports(script) - set(sys.stdlib_module_names) if importlib.util.find_spec(m) is None}
    if extra:
        return "skip", f"compiled; not run, needs {', '.join(sorted(extra))}"
    code, err = run(script)
    if code is None:
        return "fail", f"timed out after {TIMEOUT}s"
    if code:
        lines = re.findall(r'File ".*topic_code\.py", line (\d+)', err)
        where = f"line {lines[-1]}: " if lines else ""
        return "fail", where + (err.strip().splitlines() or [f"exit code {code}"])[-1]
    return "pass", ""


def topics(args):
    if args:
        return [Path(a).resolve() for a in args]
    return topic_files()


if __name__ == "__main__":
    paths = topics(sys.argv[1:])
    with ThreadPoolExecutor() as pool:
        results = list(pool.map(check, paths))
    counts = Counter(status for status, _ in results)
    for path, (status, detail) in zip(paths, results):
        if status not in ("pass", "none"):
            name = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
            print(f"{status.upper()} {name}: {detail}")
    print(f"{counts['pass']} ran and passed, {counts['compiled']} compiled only, "
          f"{counts['skip']} skipped (missing dependency), {counts['none']} without Python, {counts['fail']} failed")
    sys.exit(1 if counts["fail"] else 0)
