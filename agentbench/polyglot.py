"""Set 1: the Python and JavaScript exercises of the Aider polyglot benchmark."""

import json
import re
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from agentbench.client import ContextFull, ServerError
from agentbench.sandbox import SandboxError

ROOT = Path(__file__).parent.parent / "data" / "polyglot"
COMMIT = "7e0611e77b54e2dea774cdc0aa00cf9f7ed6144f"
TIMEOUT = 60
MAX_SECONDS = 600
# A refactoring exercise: it ships working, so its tests cannot tell a solution from no change.
EXCLUDED = {"javascript/ledger"}
SKIPPED_FILES = {"node_modules", ".meta", ".docs"}
FILE_BLOCK = re.compile(r"^FILE: *`?([\w./-]+)`?\s*\n```[^\n]*\n(.*?)^```", re.M | re.S)


@dataclass(frozen=True)
class Exercise:
    id: str
    folder: Path
    solution: tuple[str, ...]
    tests: tuple[str, ...]
    example: tuple[str, ...]

    @property
    def language(self):
        return self.id.split("/")[0]

    def command(self):
        if self.language == "python":
            return ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", *self.tests]
        return ["node", "node_modules/jest/bin/jest.js", *(f"./{t}" for t in self.tests)]


def exercises(root=ROOT):
    found = []
    for language in ("python", "javascript"):
        for folder in sorted((Path(root) / language / "exercises" / "practice").iterdir()):
            files = json.loads((folder / ".meta" / "config.json").read_text(encoding="utf-8"))["files"]
            found.append(Exercise(f"{language}/{folder.name}", folder, *(tuple(files[k]) for k in ("solution", "test", "example"))))
    return [e for e in found if e.id not in EXCLUDED]


def enabled(text):
    """A JavaScript test file with all its tests switched on; exercises ship with all but the first off."""
    return re.sub(r"\bx(test|it|describe)\(", r"\1(", re.sub(r"\b(test|it|describe)\.skip\(", r"\1(", text))


def test_text(exercise, name):
    text = (exercise.folder / name).read_text(encoding="utf-8")
    return enabled(text) if name.endswith(".js") else text


def prompt(exercise, show_tests=False):
    docs = exercise.folder / ".docs"
    parts = [(docs / n).read_text(encoding="utf-8") for n in ("introduction.md", "instructions.md", "instructions.append.md") if (docs / n).exists()]
    for name in exercise.solution:
        parts.append(f"FILE: {name}\n```\n{(exercise.folder / name).read_text(encoding='utf-8')}```")
    if show_tests:
        for name in exercise.tests:
            parts.append(f"The tests, in {name}. Do not change this file.\n```\n{test_text(exercise, name)}```")
    names = ", ".join(exercise.solution)
    parts.append(
        f"Write the solution in {names}. Keep the names and signatures that are there, tests import them. Use only the standard library. "
        "Reply with the complete new content of every file you change, each as a line `FILE: name` followed by one code block."
    )
    return "\n\n".join(parts)


def parse(exercise, reply):
    """{file: content} from a reply. A single code block without a file name counts for a single file."""
    files = {name: text for name, text in FILE_BLOCK.findall(reply) if name in exercise.solution}
    if not files and len(exercise.solution) == 1:
        blocks = re.findall(r"^```[^\n]*\n(.*?)^```", reply, re.M | re.S)
        if blocks:
            files = {exercise.solution[0]: max(blocks, key=len)}
    return files


def check(exercise, files, run):
    """(passed, output) of the exercise's own tests on `files`."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        work = Path(tmp) / "work"
        shutil.copytree(exercise.folder, work, ignore=shutil.ignore_patterns(*SKIPPED_FILES))
        for name, text in files.items():
            (work / name).write_text(text, encoding="utf-8", newline="\n")
        for name in exercise.tests:
            if name.endswith(".js"):
                (work / name).write_text(test_text(exercise, name), encoding="utf-8", newline="\n")
        code, out = run(work, exercise.command(), TIMEOUT)
        return code == 0, "The tests did not finish in time." if code == 124 else out


def solve(client, exercise, run, attempts=2, show_tests=False):
    messages = [{"role": "user", "content": prompt(exercise, show_tests)}]
    turns, end, error, passed_at = [], "failed", "", 0
    start = time.perf_counter()
    try:
        for attempt in range(1, attempts + 1):
            message, stats = client.chat(messages, timeout=MAX_SECONDS - (time.perf_counter() - start))
            turns.append(stats)
            messages.append({k: v for k, v in message.items() if v is not None})
            files = parse(exercise, message.get("content") or "")
            passed, out = check(exercise, files, run) if files else (False, "There was no code block in your reply.")
            if passed:
                end, passed_at = "passed", attempt
                break
            messages.append({"role": "user", "content": f"The tests fail:\n\n{out[-6000:]}\n\nFix the code. Reply in the same form as before."})
    except TimeoutError:
        end = "out of time"
    except ContextFull as e:
        end, error = "out of context", str(e)
    except (ServerError, SandboxError) as e:
        end, error = "engine error", str(e)
    return {"end": end, "error": error, "passed_at": passed_at, "seconds": time.perf_counter() - start, "turns": turns, "messages": messages}
