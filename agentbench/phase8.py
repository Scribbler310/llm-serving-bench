"""Phase 8: fresh tasks, tests shown, two rounds per condition. Plan and decision rule: docs/PLAN-phase8.md.

    python -m agentbench.phase8 smoke     each condition once, on tasks outside the 26
    python -m agentbench.phase8 scored    all rounds; start it again to continue

Stops everything when RAM runs low, a server dies or a task has no result.
"""

import json
import os
import subprocess
import sys
import threading
import time

from agentbench.phase7 import MODELS, ROOT, Server, free_ram, memory, stream

AGENT_TASKS = (
    "ledger-new-year ledger-void ledger-test-split jobs-skip-chain jobs-only jobs-one-summary search-stale-text search-not-phrase "
    "search-prefix search-private-store shop-ship-twice shop-half-hold shop-test-tiers web-wrong-405 web-rest-of-path web-test-bucket"
).split()
EXERCISES = (
    "python/bowling python/dominoes python/dot-dsl python/list-ops python/phone-number javascript/binary javascript/complex-numbers "
    "javascript/go-counting javascript/parallel-letter-frequency javascript/two-bucket"
).split()
# name: (model, thinking, tests shown)
CONDITIONS = {
    "glimmer-low": ("glimmer", "low", True),
    "glimmer-medium": ("glimmer", "medium", True),
    "qwen4-low": ("qwen4", "low", True),
    "glimmer-low-hidden": ("glimmer", "low", False),
    "qwen4-low-hidden": ("qwen4", "low", False),
}
SMOKE = (["web-one-pager"], ["python/hangman"])
MAX_MAIN_HOURS = 6
MIN_FREE_GIB = 2


def results(label, which):
    path = ROOT / "results" / "agentbench" / f"{label}-set{which}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def open_programs():
    listing = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout.lower()
    return [p for p in ("chrome.exe", "msedge.exe", "firefox.exe", "code.exe") if f'"{p}"' in listing]


def run(condition, label, agent_tasks, exercises):
    """Seconds of model work in this condition, over all its tasks."""
    model, effort, shown = CONDITIONS[condition]
    jobs = [(2, [] if not shown else agent_tasks, ["--repeats", "1"]), (1, exercises, ["--show-tests"] if shown else [])]
    jobs = [(which, only, more) for which, only, more in jobs if len(results(label, which)) < len(only)]
    if jobs:
        before, lowest, running, done = free_ram(), [99.0], [], threading.Event()

        def watch():
            while not done.wait(1):
                lowest[0] = min(lowest[0], free_ram())
                if lowest[0] < MIN_FREE_GIB and running:
                    print(f"GUARD: only {lowest[0]:.1f} GiB of RAM free in {label}", flush=True)
                    running[0].stop()
                    os._exit(3)

        threading.Thread(target=watch, daemon=True).start()
        with Server(model) as server:
            running.append(server)
            speed = stream(server, "Count from 1 to 100.", 200)["decode_tok_s"]
            if speed < 25:
                sys.exit(f"GUARD: {label} writes only {speed} tok/s")
            for which, only, more in jobs:
                extra = {**MODELS[model][2], "reasoning_effort": effort}
                command = [sys.executable, "-u", "-m", "agentbench.run", "--label", label, "--url", server.url, "--model", model]
                subprocess.run(
                    [*command, "--extra", json.dumps(extra), "--set", str(which), *more, "--only", *only], cwd=ROOT, check=False
                )
                if len(results(label, which)) != len(only):
                    sys.exit(f"GUARD: {label} set {which} has {len(results(label, which))} of {len(only)} results")
            row = {"label": label, "condition": condition, "speed_check_tok_s": speed, "free_ram_before_gib": round(before, 1),
                   "lowest_free_ram_gib": round(lowest[0], 1), "open": open_programs(), **memory(server), "at": time.strftime("%Y-%m-%dT%H:%M:%S")}  # fmt: skip
        done.set()
        out = ROOT / "results" / "phase8" / "conditions.jsonl"
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row) + "\n")
        print("==", json.dumps(row), flush=True)
    rows = results(label, 1) + results(label, 2)
    engine = sum(r["reason"] == "engine error" for r in rows)
    print(f"== {label}: {sum(r['passed'] for r in rows)} of {len(rows)} solved, {engine} engine errors", flush=True)
    if engine > 2:
        sys.exit(f"GUARD: {engine} engine errors in {label}")
    return sum(r["seconds"] for r in rows)


def main():
    if sys.argv[1:] == ["smoke"]:
        for condition in CONDITIONS:
            run(condition, f"p8-smoke-{condition}", *SMOKE)
    elif sys.argv[1:] == ["scored"]:
        main_seconds = 0
        for number, order in ((1, list(CONDITIONS)), (2, list(CONDITIONS)[::-1])):
            for condition in order:
                hidden = not CONDITIONS[condition][2]
                if number == 2 and hidden and 2 * main_seconds > MAX_MAIN_HOURS * 3600:
                    print(
                        f"skipped the second run of {condition}: the main conditions take over {MAX_MAIN_HOURS} hours", flush=True
                    )
                    continue
                print(f"### round {number} {condition} {time.strftime('%H:%M:%S')}", flush=True)
                seconds = run(condition, f"p8-{condition}-r{number}", AGENT_TASKS, EXERCISES)
                main_seconds += seconds if number == 1 and not hidden else 0
        print("PHASE 8 DONE", time.strftime("%H:%M:%S"), flush=True)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
