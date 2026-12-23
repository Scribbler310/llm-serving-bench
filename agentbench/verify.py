"""Checks the tasks and the sandbox before any model runs: python -m agentbench.verify

Set 2: every task has to fail untouched and pass with its reference solution.
Set 1: every exercise has to fail as shipped and pass with its reference solution.
Sandbox: no network, no writing outside the copy, a time limit.
"""

import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agentbench import polyglot, sandbox, workspace
from agentbench.tasks import TASKS


def check_task(task):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        workspace.build(task, folder)
        if workspace.score(task, folder, sandbox.run)[0]:
            return task.id, "passes untouched"
        workspace.apply(folder, task.solution)
        passed, reason = workspace.score(task, folder, sandbox.run)
        return task.id, "" if passed else reason


def check_exercise(exercise):
    if polyglot.check(exercise, {}, sandbox.run)[0]:
        return exercise.id, "passes as shipped"
    files = dict(zip(exercise.solution, ((exercise.folder / n).read_text(encoding="utf-8") for n in exercise.example), strict=False))
    passed, out = polyglot.check(exercise, files, sandbox.run)
    return exercise.id, "" if passed else out[-400:]


def check_sandbox():
    def python(code, timeout=20):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "x.py").write_text(code)
            result = sandbox.run(folder, ["python", "x.py"], timeout)
            return result, sorted(p.name for p in Path(folder).iterdir())

    (code, out), _ = python("import socket\nsocket.create_connection(('1.1.1.1', 53), 3)")
    yield "sandbox: network", "" if code != 0 and "unreachable" in out else out
    (code, out), files = python("open('new', 'w').write('x')\ntry:\n    open('/work/new', 'w')\nexcept OSError as e:\n    print('refused', e)")
    yield "sandbox: folder is read-only", "" if code == 0 and "refused" in out and files == ["x.py"] else out + str(files)
    (code, out), _ = python("import os\nprint(os.getuid())\nopen('/etc/x', 'w')")
    yield "sandbox: unprivileged", "" if code != 0 and not out.startswith("0\n") else out
    (code, out), _ = python("while True: pass", 3)
    yield "sandbox: time limit", "" if code == 124 else f"exit code {code}"
    (code, out), _ = python("x = [b'x' * 10**7 for _ in range(10**4)]")
    yield "sandbox: memory limit", "" if code != 0 else out


def main():
    sandbox.build_image()
    with ThreadPoolExecutor(6) as pool:
        results = [*check_sandbox(), *pool.map(check_task, TASKS), *pool.map(check_exercise, polyglot.exercises())]
    bad = [(name, why) for name, why in results if why]
    for name, why in bad:
        print(f"BAD  {name}: {why}")
    print(f"{len(results) - len(bad)} of {len(results)} checks passed")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
