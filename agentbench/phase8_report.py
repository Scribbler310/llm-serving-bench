"""Phase 8 numbers from the saved runs: python -m agentbench.phase8_report

Writes results/phase8/summary.json and prints the tables. Failure labels are read from results/phase8/failures.json;
the script stops if a failed run has no label.
"""

import json
import random

from agentbench.phase8 import AGENT_TASKS, CONDITIONS, EXERCISES, ROOT, results

OUT = ROOT / "results" / "phase8"
DRAWS = 10_000
PAIRS = (  # name, first, second, tasks compared
    ("medium minus low", "glimmer-medium", "glimmer-low", AGENT_TASKS + EXERCISES),
    ("Glimmer low minus Qwen4 low", "glimmer-low", "qwen4-low", AGENT_TASKS + EXERCISES),
    ("Glimmer: tests shown minus hidden", "glimmer-low", "glimmer-low-hidden", EXERCISES),
    ("Qwen4: tests shown minus hidden", "qwen4-low", "qwen4-low-hidden", EXERCISES),
)


def load(condition):
    return [{**r, "round": n, "set": s} for n in (1, 2) for s in (1, 2) for r in results(f"p8-{condition}-r{n}", s)]


def measures(rows):
    failed, solved = [r for r in rows if not r["passed"]], sum(r["passed"] for r in rows)
    tokens, seconds = sum(r["completion_tokens"] for r in rows), sum(r["seconds"] for r in rows)
    lost_tokens, lost_seconds = sum(r["completion_tokens"] for r in failed), sum(r["seconds"] for r in failed)
    exercises = [r for r in rows if r["set"] == 1]
    return {
        "runs": len(rows),
        "solved": solved,
        "solved_per_round": [sum(r["passed"] for r in rows if r["round"] == n) for n in (1, 2)],
        "agent_tasks_solved": sum(r["passed"] for r in rows if r["set"] == 2),
        "exercises_solved": sum(r["passed"] for r in exercises),
        "minutes": round(seconds / 60, 1),
        "tasks_per_hour": round(3600 * solved / seconds, 1),
        "tokens_per_solved": round(tokens / solved),
        "writing_tok_s": round(tokens / sum(r["model_seconds"] for r in rows), 1),
        "failed_runs": len(failed),
        "tokens_per_failed_run": round(lost_tokens / len(failed)) if failed else 0,
        "seconds_per_failed_run": round(lost_seconds / len(failed)) if failed else 0,
        "failure_share_of_tokens": round(lost_tokens / tokens, 3),
        "failure_share_of_time": round(lost_seconds / seconds, 3),
        "first_try": sum(r["passed_at"] == 1 for r in exercises),
        "after_retry": sum(r["passed_at"] == 2 for r in exercises),
        "malformed_calls": sum(r.get("bad_calls", 0) for r in rows),
        "engine_errors": sum(r["reason"] == "engine error" for r in rows),
    }


def difference(first, second, tasks):
    """Solved per round, first minus second, with a 95% bootstrap interval over tasks."""
    per_task = [sum(r["passed"] for r in first if r["task"] == t) / 2 - sum(r["passed"] for r in second if r["task"] == t) / 2 for t in tasks]
    rng = random.Random(8)
    draws = sorted(sum(rng.choices(per_task, k=len(per_task))) for _ in range(DRAWS))
    return {"tasks": len(tasks), "difference": sum(per_task), "low": draws[int(0.025 * DRAWS)], "high": draws[int(0.975 * DRAWS) - 1]}


def both_solved(first, second):
    """Tokens and seconds of each side on the task and round pairs that both solved."""
    a, b = ({(r["task"], r["round"]): r for r in rows if r["passed"]} for rows in (first, second))
    keys = a.keys() & b.keys()
    return {"pairs": len(keys), **{f"{k}_{side}": round(sum(x[i][k] for i in keys)) for k in ("completion_tokens", "seconds") for side, x in (("first", a), ("second", b))}}  # fmt: skip


def main():
    rows = {c: load(c) for c in CONDITIONS}
    labels = json.loads((OUT / "failures.json").read_text(encoding="utf-8"))
    known = {(f["condition"], f["round"], f["task"]): f["type"] for f in labels}
    failed = [(c, r["round"], r["task"]) for c in rows for r in rows[c] if not r["passed"]]
    assert sorted(failed) == sorted(known), "labels and failed runs do not match"
    out = {"conditions": {}, "pairs": {}}
    for c in rows:
        types = [t for (condition, _, _), t in known.items() if condition == c]
        never = [t for t in AGENT_TASKS + EXERCISES if (c, 1, t) in known and (c, 2, t) in known]
        out["conditions"][c] = {**measures(rows[c]), "failure_types": {t: types.count(t) for t in sorted(set(types))}, "failed_both_rounds": never}
    for name, a, b, tasks in PAIRS:
        first, second = ([r for r in rows[c] if r["task"] in tasks] for c in (a, b))
        out["pairs"][name] = {**difference(first, second, tasks), **both_solved(first, second)}
    (OUT / "summary.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
