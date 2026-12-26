"""Runs one model on the tasks and appends a line per task to results/agentbench/<label>.jsonl.

    python -m agentbench.run --label qwen4-3bit --url http://127.0.0.1:18090 --model qwen4 \
        --extra '{"reasoning_effort": "low"}' --set 1

Start it again to continue: finished tasks are skipped. Full transcripts go to results/raw/ (not in git).
"""

import argparse
import json
import tempfile
import time
from pathlib import Path

from agentbench import agent, polyglot, sandbox, workspace
from agentbench.client import Client
from agentbench.tasks import TASKS

RESULTS = Path(__file__).parent.parent / "results"


def jobs(which, repeats):
    if which == 1:
        return [(e.id, 1, e) for e in polyglot.exercises()]
    return [(t.id, r, t) for r in range(1, repeats + 1) for t in TASKS]


def run_one(which, client, job, run, show_tests=False):
    if which == 1:
        record = polyglot.solve(client, job, run, show_tests=show_tests)
        record["passed"] = record["end"] == "passed"
        record["reason"] = "" if record["passed"] else "wrong answer" if record["end"] == "failed" else record["end"]
        return record
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        workspace.build(job, folder)
        record = agent.solve(client, job.prompt, folder, run)
        record["passed"], detail = workspace.score(job, folder, run)
        record["reason"] = "" if record["passed"] else agent.failure(record)
        record["detail"] = "" if record["passed"] else detail
        return record


def summary(record):
    turns = record["turns"]
    return {
        **{k: record.get(k) for k in ("passed", "reason", "detail", "end", "error", "passed_at", "bad_calls") if record.get(k) is not None},
        "seconds": round(record["seconds"], 2),
        "steps": len(turns),
        "endless_replies": sum(t.get("finish") == "length" for t in turns),
        "model_seconds": round(sum(t["seconds"] for t in turns), 2),
        **{k: sum(t[k] or 0 for t in turns) for k in ("prompt_tokens", "cached_tokens", "completion_tokens")},
    }


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--label", required=True)
    p.add_argument("--url", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--set", type=int, choices=(1, 2), required=True)
    p.add_argument("--extra", type=json.loads, default={}, help="JSON that goes into every request")
    p.add_argument("--repeats", type=int, default=3, help="runs per task in Set 2")
    p.add_argument("--show-tests", action="store_true", help="add the test file to the prompt in Set 1")
    p.add_argument("--only", nargs="*", help="task ids")
    a = p.parse_args()

    out = RESULTS / "agentbench" / f"{a.label}-set{a.set}.jsonl"
    raw = RESULTS / "raw" / "agentbench" / f"{a.label}-set{a.set}"
    out.parent.mkdir(parents=True, exist_ok=True)
    raw.mkdir(parents=True, exist_ok=True)
    done = {(r["task"], r["run"]) for r in map(json.loads, out.read_text(encoding="utf-8").splitlines())} if out.exists() else set()
    sandbox.build_image()
    client = Client(a.url, a.model, a.extra)
    for task, n, job in jobs(a.set, a.repeats):
        if (task, n) in done or (a.only and task not in a.only):
            continue
        record = run_one(a.set, client, job, sandbox.run, a.show_tests)
        shown = {"show_tests": a.show_tests} if a.set == 1 else {}
        line = {"task": task, "run": n, **summary(record), **shown, "extra": a.extra, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        (raw / f"{task.replace('/', '_')}-{n}.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
        with out.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(line) + "\n")
        print(f"{'pass' if line['passed'] else 'FAIL'}  {task} #{n}  {line['seconds']:.0f}s  {line['steps']} steps  {line['reason']}", flush=True)


if __name__ == "__main__":
    main()
