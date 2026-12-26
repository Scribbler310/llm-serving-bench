"""Scores of the Phase 9 tests: python -m agentbench.phase9_report

Documents are compared with the answer key, road pictures with the hand labels. Website findings are judged by hand in
results/phase9/judged.json; this only counts them. Writes results/phase9/summary.json, without any text of the private page.
"""

import json
import re
from collections import Counter
from statistics import mean

from agentbench.phase9 import RAW, ROOT

OUT = ROOT / "results" / "phase9"


def rows(name):
    return [json.loads(line) for line in (RAW / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()]


def cost(answers):
    return {"seconds": round(mean(r["seconds"] for r in answers), 1), "projector_s": round(mean(r["encode_s"] or 0 for r in answers), 1),
            "tokens": round(mean(r["tokens"] for r in answers)), "decode_tok_s": round(mean(r["decode_tok_s"] for r in answers), 1)}  # fmt: skip


def plain(x):
    return re.sub(r"[\s–—-]+", " ", str(x or "")).strip().lower().removeprefix("https://")


def same_number(v):
    """2 for two, and 6 for 6x: the same number written differently is not an error."""
    return "2" if v == "two" else v.removesuffix("x")


def document(answers):
    key = json.loads((RAW / "private" / "truth.json").read_text(encoding="utf-8"))
    out = []
    for r in answers:
        got, right, wrong = r["json"] or {}, 0, []

        def check(where, true, answer, right_if=None, wrong=wrong):
            nonlocal right
            ok = right_if if right_if is not None else plain(true) == plain(answer)
            right += ok
            if not ok:
                wrong.append(where)

        for k in ("name", "location", "phone", "email", "linkedin", "github", "website", "work_authorization"):
            check(k, key[k], got.get(k))
        for part in ("education", "experience", "projects"):
            for n, true in enumerate(key[part]):
                answer = (got.get(part) or [])[n : n + 1] or [{}]
                for k, v in true.items():
                    a = answer[0].get(k)
                    # The company may come with its city, as it is written on the page.
                    same = (
                        sorted(map(plain, v)) == sorted(map(plain, a or []))
                        if k == "tools"
                        else plain(a).startswith(plain(v))
                        if k == "company"
                        else None
                    )
                    check(f"{part}.{n}.{k}", v, a, same)
        values = [
            plain(re.sub(r"\s*(million|hours|requests/s|events/s|minutes)$", "", str(n.get("value"))))
            for n in got.get("numbers") or []
        ]
        values = [same_number(v) for v in values]
        have, want = Counter(values), Counter(same_number(plain(v)) for v in key["numbers"])
        extra = [
            bool(got.get("date_of_birth")),
            bool(got.get("certifications")),
            bool(((got.get("education") or [{}, {}])[1:2] or [{}])[0].get("gpa")),
        ]
        out.append({"fields_right": right, "fields": right + len(wrong), "fields_wrong": wrong, "numbers_right": sum((have & want).values()), "numbers": sum(want.values()),
                    "numbers_missing": sum((want - have).values()), "numbers_not_on_list": sum((have - want).values()), "empty_fields_filled": sum(extra)})  # fmt: skip
    return {"runs": out, **cost(answers)}


def road(answers):
    def score(pick, part):
        water, clear = [p for p in part if p["truth"] == "water"], [p for p in part if p["truth"] == "clear"]
        return {"floods_found": sum(pick(p) == "water" for p in water), "floods": len(water), "false_alarms": sum(pick(p) == "water" for p in clear), "clear": len(clear),
                "not_sure": sum(pick(p) not in ("water", "clear") for p in part)}  # fmt: skip

    mine = lambda p: (p["json"] or {}).get("answer", "unreadable")  # noqa: E731
    runs = {n: [r for r in answers if r["run"] == n] for n in (1, 2)}
    return {"glimmer": {f"run_{n}": score(mine, part) for n, part in runs.items()}, "flood_model": score(lambda p: p["flood_model"], runs[1]),
            "gemma4": score(lambda p: p["gemma4"], runs[1]), "same_answer_twice": sum(mine(a) == mine(b) for a, b in zip(runs[1], runs[2], strict=True)),
            "wrong": [f"{p['label']}{' night' if p['night'] == '1' else ''}, run {p['run']}: {mine(p)}" for p in answers if mine(p) != p["truth"]], **cost(answers)}  # fmt: skip


def site(answers):
    judged = json.loads((OUT / "judged.json").read_text(encoding="utf-8"))
    clean = [f for f in judged if f["set"] == "clean"]
    planted = [f for f in judged if f["set"] == "planted"]
    pictures = {(r["set"], r["view"], r["size"], r["run"]) for r in answers}
    hit = {(f["view"], f["size"], f["run"]) for f in planted if f["verdict"] == "planted"}
    return {"clean": {"pictures": sum(p[0] == "clean" for p in pictures), "findings": len(clean), **Counter(f["verdict"] for f in clean)},
            "planted": {"pictures": sum(p[0] == "planted" for p in pictures), "found": len(hit), "missed": sorted("-".join(map(str, p[1:])) for p in pictures if p[0] == "planted" and p[1:] not in hit),
                        "other_findings": dict(Counter(f["verdict"] for f in planted if f["verdict"] != "planted"))}, **cost(answers)}  # fmt: skip


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    summary = {
        "document_2048": document(rows("document-2048")),
        "document_1024": document(rows("document-1024")),
        "document_2048_card": document(rows("document-2048-card")),
        "road": road(rows("road")),
    }
    if (OUT / "judged.json").exists():
        summary["site"] = site(rows("site"))
    by_size = Counter(
        r["size"]
        for r in rows("site")
        if r["set"] == "planted" and f"{r['view']}-{r['size']}-{r['run']}" not in summary["site"]["planted"]["missed"]
    )
    summary["site"]["planted"]["found_by_size"] = by_size
    summary["memory"] = rows("memory-scored")
    (OUT / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
