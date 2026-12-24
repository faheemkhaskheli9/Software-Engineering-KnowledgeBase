"""Self-test for check_code: result kinds, line mapping and isolation.

Run:  python test_check_code.py   (stdlib only, also in CI)
Fixtures are harmless and use a fake token. The filesystem and network checks
only run inside the CI container (KB_SANDBOX=1), which is what enforces them.
"""
import os
import tempfile
from pathlib import Path

from check_code import check, run


def topic(tmp, text):
    path = Path(tmp, "t.md")
    path.write_text(text, encoding="utf-8")
    return check(path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        cases = {
            "pass": "```python\nx = 1\n```\n\ntext\n\n```python\nassert x == 1\n```\n",
            "compiled": "```python fragment\nundefined_name()\n```\n",
            "skip": "```python\nimport no_such_package_xyz\n```\n",
            "none": "```sh\nls\n```\n",
            "fail": "# T\n\n```python\nx = 1\n```\n\n```python\nassert x == 2, 'boom'\n```\n",
        }
        for want, text in cases.items():
            got, detail = topic(tmp, text)
            assert got == want, (want, got, detail)
        assert detail == "line 8: AssertionError: boom", detail  # a line of the Markdown file
        future = "```python\nx = 1\n```\n```python\nfrom __future__ import annotations\nassert x == 2\n```\n"
        assert topic(tmp, future) == ("fail", "line 6: AssertionError")  # allowed in a later block, lines unchanged
        got, detail = topic(tmp, "text\n```python fragment\ndef f(:\n```\n")
        assert got == "fail" and "line 3" in detail, detail
    print("check_code self-test: five result kinds and Markdown line numbers")

    os.environ["FAKE_TOKEN"] = "not-a-secret"
    assert run("import os, sys; sys.exit('FAKE_TOKEN' in os.environ)")[0] == 0
    assert run("import os, sys; sys.exit(os.listdir('.') != ['topic_code.py'])")[0] == 0
    assert run("while True: pass", timeout=1)[0] is None
    if os.name == "posix":
        assert run("b = bytearray(8 * 2**30)")[0] == 1, "memory limit not applied"
    print("check_code self-test: clean environment, temp dir, timeout and memory limit")

    if os.environ.get("KB_SANDBOX"):
        code, err = run("import socket; socket.create_connection(('1.1.1.1', 443), timeout=3)")
        assert code == 1 and "unreachable" in err.lower(), err
        for target in ("/repo/x", "/etc/x"):
            assert run(f"open({target!r}, 'w')")[0] == 1, f"{target} is writable"
        print("check_code self-test: no network, read-only file system")
