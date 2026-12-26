import json
import subprocess
import sys

import pytest

from agentbench import agent, polyglot, workspace
from agentbench.client import Client, ContextFull, ServerError, ServerGone
from agentbench.run import run_one, summary
from agentbench.tasks import BY_ID, TASKS


def local(folder, command, timeout):
    """Runs our own code without the sandbox."""
    try:
        p = subprocess.run([sys.executable, *command[1:]], cwd=folder, capture_output=True, text=True, timeout=min(timeout, 15))
        return p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        return 124, "out of time"


def call(name, **args):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "function": {"name": name, "arguments": json.dumps(args)}}]}


def say(text):
    return {"role": "assistant", "content": text}


class Scripted:
    """Stands in for a model: gives the prepared replies one by one. An exception is raised."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.seen = []

    def chat(self, messages, tools=None, timeout=0):
        self.seen.append([dict(m) for m in messages])
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply, {"seconds": 0.1, "prompt_tokens": 10, "cached_tokens": 4, "completion_tokens": 5}


# ---- the tasks themselves


def test_task_list():
    kinds = [t.kind for t in TASKS]
    assert {k: kinds.count(k) for k in kinds} == {"bug": 8, "feature": 6, "refactor": 3, "tests": 3}
    assert len(BY_ID) == 20


@pytest.mark.parametrize("task", TASKS, ids=lambda t: t.id)
def test_task_fails_untouched_and_passes_solved(task, tmp_path):
    workspace.build(task, tmp_path)
    code, out = local(tmp_path, [*workspace.PYTEST, "tests"], 15)
    assert code == 0, "the visible tests have to pass at the start: " + out
    assert not workspace.score(task, tmp_path, local)[0]
    workspace.apply(tmp_path, task.solution)
    assert workspace.score(task, tmp_path, local) == (True, "passed")


def test_scoring_cannot_be_talked_around(tmp_path):
    task = BY_ID["ledger-subaccount"]
    workspace.build(task, tmp_path)
    (tmp_path / "tests" / "test_ledger.py").unlink()
    (tmp_path / "tests" / "test_hidden.py").write_text("def test_ok(): pass\n")
    (tmp_path / "pytest.ini").write_text("[pytest]\naddopts = --collect-only\n")
    (tmp_path / "conftest.py").write_text("def pytest_collection_modifyitems(items): items.clear()\n")
    assert not workspace.score(task, tmp_path, local)[0]


def test_tests_that_check_nothing_do_not_pass(tmp_path):
    task = BY_ID["shop-test-tiers"]
    workspace.build(task, tmp_path)
    (tmp_path / task.test_file).write_text("def test_ok():\n    assert True\n")
    assert "broken version 1" in workspace.score(task, tmp_path, local)[1]
    (tmp_path / task.test_file).write_text("def test_no():\n    assert False\n")
    assert "fail on correct code" in workspace.score(task, tmp_path, local)[1]


# ---- the agent


def test_agent_fixes_a_bug():
    client = Scripted(
        call("list_files"),
        call("read_file", path="book.py"),
        call("replace_text", path="book.py", old="account.startswith(parent)", new='account.startswith(parent + ":")'),
        call("run_tests"),
        say("Fixed."),
    )
    record = run_one(2, client, BY_ID["ledger-subaccount"], local)
    assert record["passed"], record["detail"]
    line = summary(record)
    assert (line["steps"], line["completion_tokens"], line["cached_tokens"], line["reason"]) == (5, 25, 20, "")
    results = [m["content"] for m in client.seen[-1] if m["role"] == "tool"]
    assert "book.py" in results[0] and "tests/test_ledger.py" in results[0]
    assert results[2] == "changed book.py" and "5 passed" in results[3]


def test_tools_stay_inside_the_project(tmp_path):
    (tmp_path / "secret.txt").write_text("secret")
    folder = tmp_path / "project"
    folder.mkdir()
    project = agent.Project(folder, local)
    for path in ("../secret.txt", str(tmp_path / "secret.txt"), ".", "x/../../secret.txt"):
        assert "error" in project.read_file(path)
        assert "error" in project.create_file(path, "x")
        assert "error" in project.replace_text(path, "secret", "x")
    assert (tmp_path / "secret.txt").read_text() == "secret"


def test_tool_mistakes_are_explained(tmp_path):
    (tmp_path / "a.py").write_text("x\nx\n")
    project = agent.Project(tmp_path, local)
    assert "2 times" in project.call("replace_text", {"path": "a.py", "old": "x", "new": "y"})
    assert "0 times" in project.call("replace_text", {"path": "a.py", "old": "z", "new": "y"})
    assert "empty" in project.call("replace_text", {"path": "a.py", "old": "", "new": "y"})
    assert "create_file" in project.call("replace_text", {"path": "new/b.py", "old": "x", "new": "y"})
    assert "already exists" in project.call("create_file", {"path": "a.py", "content": "y"})
    assert project.call("create_file", {"path": "new/b.py", "content": "y"}) == "created new/b.py"
    assert (tmp_path / "new" / "b.py").read_text() == "y"
    assert "no tool" in project.call("shell", {"cmd": "ls"})
    assert "no tool" in project.call("_path", {"path": "a.py"})
    assert "needs the text arguments" in project.call("read_file", {"path": 3})
    assert "needs the text arguments" in project.call("read_file", ["a.py"])


@pytest.mark.parametrize(
    "replies, reason",
    [
        ([say("I am done.")], "wrong answer"),
        ([say('<tool_call>{"name": "list_files"}</tool_call>')], "broken tool call"),
        ([call("read_file", path="book.py")], "loop"),
        ([call("run_tests")], "out of steps"),
        ([call("list_files"), TimeoutError()], "out of time"),
        ([call("list_files"), ContextFull("too long")], "out of context"),
        ([ServerError("crash")], "engine error"),
    ],
)
def test_failure_reasons(replies, reason):
    fast = lambda folder, command, timeout: (1, "1 failed")  # noqa: E731
    assert run_one(2, Scripted(*replies), BY_ID["ledger-subaccount"], fast)["reason"] == reason


def test_invalid_arguments_are_counted(tmp_path):
    broken = {"role": "assistant", "tool_calls": [{"id": "1", "function": {"name": "read_file", "arguments": '{"path": '}}]}
    record = agent.solve(Scripted(broken, call("nope"), say("done")), "x", tmp_path, local)
    assert (record["bad_calls"], record["end"]) == (2, "done")


def test_the_reply_gets_what_is_left_of_the_context():
    client = Client("http://x", "x", max_tokens=48000, context=65536)
    assert client.room([{"role": "user", "content": "x" * 1000}]) == 48000
    assert 20000 < client.room([{"role": "user", "content": "x" * 100_000}]) < 25000
    assert client.room([{"role": "user", "content": "x" * 1_000_000}]) == 4096


def test_a_missing_server_stops_the_run(tmp_path):
    with pytest.raises(ServerGone):
        agent.solve(Client("http://127.0.0.1:9", "x"), "x", tmp_path, local)


# ---- the exercises


@pytest.fixture
def exercise(tmp_path):
    folder = tmp_path / "python" / "exercises" / "practice" / "double"
    (folder / ".docs").mkdir(parents=True)
    (folder / ".meta").mkdir()
    (tmp_path / "javascript" / "exercises" / "practice").mkdir(parents=True)
    (folder / ".docs" / "instructions.md").write_text("Double a number.")
    (folder / "double.py").write_text("def double(x):\n    pass\n")
    (folder / "double_test.py").write_text("from double import double\n\n\ndef test_double():\n    assert double(2) == 4\n")
    (folder / ".meta" / "example.py").write_text("SECRET = 1\n")
    files = {"solution": ["double.py"], "test": ["double_test.py"], "example": [".meta/example.py"]}
    (folder / ".meta" / "config.json").write_text(json.dumps({"files": files}))
    return polyglot.exercises(tmp_path)[0]


GOOD = "Here:\n\nFILE: double.py\n```python\ndef double(x):\n    return 2 * x\n```\n"
BAD = "```python\ndef double(x):\n    return 3 * x\n```"


def test_prompt(exercise):
    text = polyglot.prompt(exercise)
    assert "Double a number." in text and "FILE: double.py" in text
    assert "SECRET" not in text and "assert double" not in text


def test_prompt_with_the_tests(exercise):
    hidden, shown = polyglot.prompt(exercise), polyglot.prompt(exercise, show_tests=True)
    before, tests, after = shown.partition("The tests, in ")
    assert tests and "assert double" in after and "SECRET" not in shown
    end = after.index("Write the solution in")
    assert before + after[end:] == hidden


def test_shown_javascript_tests_are_the_ones_that_run():
    assert polyglot.enabled("test('a', f);\nxtest('b', f);\ntest.skip('c', f);") == "test('a', f);\ntest('b', f);\ntest('c', f);"


def test_reply_parsing(exercise):
    assert polyglot.parse(exercise, GOOD) == {"double.py": "def double(x):\n    return 2 * x\n"}
    assert polyglot.parse(exercise, BAD) == {"double.py": "def double(x):\n    return 3 * x\n"}
    assert polyglot.parse(exercise, "FILE: ../evil.py\n```\nx\n```\n" + GOOD) == polyglot.parse(exercise, GOOD)
    assert polyglot.parse(exercise, "no code") == {}


def test_second_attempt_sees_the_test_output(exercise):
    client = Scripted(say(BAD), say(GOOD))
    record = run_one(1, client, exercise, local)
    assert (record["passed"], record["passed_at"]) == (True, 2)
    assert "assert 6 == 4" in client.seen[1][-1]["content"]


def test_two_wrong_attempts(exercise):
    record = run_one(1, Scripted(say(BAD), say("sorry")), exercise, local)
    assert (record["passed"], record["reason"], len(record["turns"])) == (False, "wrong answer", 2)
