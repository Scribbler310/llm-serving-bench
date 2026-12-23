"""The agent: a loop that lets a model look at a folder, edit it and run its tests."""

import json
import time
from collections import Counter
from pathlib import Path

from agentbench.client import ContextFull, ServerError
from agentbench.sandbox import SandboxError
from agentbench.workspace import PYTEST

SYSTEM = (
    "You are a software engineer working in a small Python project. Use the tools to look at the code, make the change "
    "you are asked for, and check it by running the tests. The project uses only the standard library and pytest. "
    "Change only what the task needs. When you are done, reply with one short sentence and no tool call."
)
MAX_STEPS = 30
MAX_SECONDS = 600
MAX_READ = 20_000  # characters per answer
TEST_TIMEOUT = 30


def _tool(name, description, **params):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {k: {"type": "string", "description": v} for k, v in params.items()},
                "required": list(params),
            },
        },
    }


TOOLS = [
    _tool("list_files", "List all files of the project."),
    _tool("read_file", "Read a file.", path="Path from the project folder, such as tests/test_a.py"),
    _tool(
        "replace_text",
        "Replace text in an existing file. `old` must occur exactly once in the file.",
        path="Path from the project folder",
        old="The exact text to replace, including line breaks and indentation",
        new="The text to put there",
    ),
    _tool("create_file", "Create a new file.", path="Path from the project folder", content="The whole content of the file"),
    _tool("run_tests", "Run all tests in tests/ and show the output."),
]


class Project:
    """The tools, on one folder. Every method returns the text the model gets to see."""

    def __init__(self, folder, run):
        self.folder = Path(folder).resolve()
        self.run = run

    def call(self, name, args):
        wanted = next((t["function"]["parameters"]["required"] for t in TOOLS if t["function"]["name"] == name), None)
        if wanted is None:
            return f"error: there is no tool {name}"
        if not isinstance(args, dict) or any(not isinstance(args.get(k), str) for k in wanted):
            return f"error: {name} needs the text arguments: {', '.join(wanted) or 'none'}"
        return getattr(self, name)(**{k: args[k] for k in wanted})

    def _path(self, path):
        full = (self.folder / path).resolve()
        return full if full.is_relative_to(self.folder) and full != self.folder else None

    def list_files(self):
        files = (p.relative_to(self.folder) for p in self.folder.rglob("*") if p.is_file())
        return "\n".join(sorted(p.as_posix() for p in files if "__pycache__" not in p.parts))

    def read_file(self, path):
        full = self._path(path)
        if full is None or not full.is_file():
            return f"error: no file {path}"
        text = full.read_text(encoding="utf-8", errors="replace")
        return text if len(text) <= MAX_READ else text[:MAX_READ] + "\n[cut]"

    def replace_text(self, path, old, new):
        full = self._path(path)
        if full is None:
            return "error: the path has to be inside the project"
        if not full.is_file():
            return f"error: no file {path}; use create_file for a new one"
        if not old:
            return "error: `old` is empty"
        text = full.read_text(encoding="utf-8", errors="replace")
        count = text.count(old)
        if count != 1:
            return f"error: `old` occurs {count} times in {path}, it has to be exactly once"
        full.write_text(text.replace(old, new), encoding="utf-8", newline="\n")
        return f"changed {path}"

    def create_file(self, path, content):
        full = self._path(path)
        if full is None:
            return "error: the path has to be inside the project"
        if full.exists():
            return f"error: {path} already exists; use replace_text to change it"
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(content, encoding="utf-8", newline="\n")
        return f"created {path}"

    def run_tests(self):
        code, out = self.run(self.folder, [*PYTEST, "tests"], TEST_TIMEOUT)
        if code == 124:
            return f"The tests did not finish within {TEST_TIMEOUT} seconds."
        return out if len(out) <= MAX_READ else out[-MAX_READ:]


def solve(client, prompt, folder, run, max_steps=MAX_STEPS, max_seconds=MAX_SECONDS):
    """Let the model work on `folder`. Returns a record of the run; scoring happens elsewhere.

    `end` is one of: done, steps, time, context, server (the engine or the sandbox failed).
    """
    project = Project(folder, run)
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]
    calls, turns, bad_calls = Counter(), [], 0
    start = time.perf_counter()
    end, error = "steps", ""
    try:
        for _ in range(max_steps):
            left = max_seconds - (time.perf_counter() - start)
            if left <= 0:
                end = "time"
                break
            message, stats = client.chat(messages, TOOLS, timeout=left)
            turns.append(stats)
            messages.append({k: v for k, v in message.items() if v is not None})
            if not message.get("tool_calls"):
                end = "done"
                break
            for call in message["tool_calls"]:
                name, raw = call["function"]["name"], call["function"].get("arguments") or "{}"
                try:
                    args = json.loads(raw) if isinstance(raw, str) else raw
                except ValueError:
                    answer = "error: the arguments are not valid JSON"
                else:
                    calls[(name, json.dumps(args, sort_keys=True))] += 1
                    answer = project.call(name, args)
                bad_calls += answer.startswith(("error: the arguments", "error: there is no tool")) or " needs the text " in answer[:60]
                messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": answer})
    except TimeoutError:
        end = "time"
    except ContextFull as e:
        end, error = "context", str(e)
    except (ServerError, SandboxError) as e:
        end, error = "server", str(e)
    return {
        "end": end,
        "error": error,
        "seconds": time.perf_counter() - start,
        "turns": turns,
        "bad_calls": bad_calls,
        "most_repeated_call": max((n for (name, _), n in calls.items() if name != "run_tests"), default=0),
        "messages": messages,
    }


def failure(record):
    """Why a run that did not pass failed: one label per run."""
    last = record["messages"][-1]
    if record["end"] == "server":
        return "engine error"
    if record["end"] == "context":
        return "out of context"
    if record["turns"] and record["turns"][-1].get("finish") == "length":
        return "endless reply"
    if record["most_repeated_call"] >= 5:
        return "loop"
    if record["end"] in ("time", "steps"):
        return "out of time" if record["end"] == "time" else "out of steps"
    if last.get("role") == "assistant" and "<tool_call" in (last.get("content") or ""):
        return "broken tool call"
    return "wrong answer"
