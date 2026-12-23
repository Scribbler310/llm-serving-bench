"""Builds a task's folder and scores it. Commands run through a `run(folder, command, timeout)`
function that returns (exit code, output), so the same code works in the sandbox and in tests."""

import shutil
import tempfile
from pathlib import Path

from agentbench.tasks import Task

REPOS = Path(__file__).parent / "repos"
PYTEST = ["python", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"]
SCORE_TIMEOUT = 60


def apply(folder, edits):
    for name, old, new in edits:
        path = Path(folder) / name
        if not old:
            if path.exists():
                raise ValueError(f"{name} already exists")
            path.write_text(new, encoding="utf-8", newline="\n")
            continue
        text = path.read_text(encoding="utf-8")
        if text.count(old) != 1:
            raise ValueError(f"{name}: old text occurs {text.count(old)} times: {old[:60]!r}")
        path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")


def build(task: Task, folder):
    """Write the starting point of `task` into the empty folder `folder`."""
    shutil.copytree(REPOS / task.repo, folder, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    apply(folder, task.start)


def score(task: Task, folder, run):
    """(passed, reason) for the state of `folder`. Works on copies: `folder` is not changed."""
    if task.kind == "tests":
        return _score_tests(task, folder, run)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        copy = _copy(folder, tmp)
        # The visible tests come from the original, so deleting or weakening them does not help.
        shutil.rmtree(copy / "tests", ignore_errors=True)
        shutil.copytree(REPOS / task.repo / "tests", copy / "tests")
        (copy / "tests" / "test_hidden.py").write_text(task.hidden, encoding="utf-8")
        for extra in ("conftest.py", "pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini"):
            (copy / extra).unlink(missing_ok=True)
        code, out = run(copy, PYTEST + ["tests"], SCORE_TIMEOUT)
        return code == 0, "passed" if code == 0 else _last_lines(out)


def _score_tests(task, folder, run):
    written = Path(folder) / task.test_file
    if not written.is_file():
        return False, f"{task.test_file} was not written"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for i, mutant in enumerate(((), *task.mutants)):
            copy = Path(tmp) / str(i)
            build(task, copy)
            (copy / task.test_file).write_bytes(written.read_bytes())
            apply(copy, mutant)
            code, out = run(copy, PYTEST + [task.test_file], SCORE_TIMEOUT)
            if i == 0 and code != 0:
                return False, "the tests fail on correct code: " + _last_lines(out)
            if i > 0 and code != 1:  # 1 means tests ran and failed; 2 to 5 mean they did not run
                return False, f"broken version {i} of {len(task.mutants)} was not caught (pytest exit code {code})"
    return True, "passed"


def _copy(folder, tmp):
    copy = Path(tmp) / "work"
    shutil.copytree(folder, copy, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    return copy


def _last_lines(out, n=6):
    return "\n".join(out.strip().splitlines()[-n:])[-600:]
