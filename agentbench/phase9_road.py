"""Draws the 20 road pictures of Phase 9 Test D. Run with road-flood-watch's Python, from its folder; it only reads there.

cd ../road-flood-watch && PYTHONPATH=src .venv/Scripts/python -B ../llm-serving-bench/agentbench/phase9_road.py
"""

import base64
import csv
import json
import random
from pathlib import Path

from flood import data
from flood.ask import RULE, drawn

OUT = Path(__file__).parent.parent / "results" / "raw" / "phase9" / "private" / "road"
OUT.mkdir(parents=True, exist_ok=True)
rows = data.labelled("locked")
rng = random.Random(9)
chosen = [
    r
    for label, n in (("covered", 5), ("part", 5), ("puddle", 4), ("wet", 3), ("dry", 3))
    for r in rng.sample([x for x in rows if x["label"] == label], n)
]
wrong = {r["path"] for r in csv.DictReader(open("labels/failures.csv", encoding="utf-8")) if r["source"] == "locked"}
gemma = json.loads(Path("runs/ask/gemma4-12b_alone.json").read_text())
index = []
for n, r in enumerate(chosen):
    (OUT / f"{n:02}.jpg").write_bytes(base64.b64decode(drawn(r["path"], r["view"])))
    truth = "water" if r["label"] in ("covered", "part") else "clear"
    other = "clear" if truth == "water" else "water"
    index.append(
        {
            "n": n,
            "label": r["label"],
            "night": r["night"],
            "truth": truth,
            "flood_model": other if r["path"] in wrong else truth,
            "gemma4": gemma[r["path"]]["answer"],
        }
    )
(OUT / "index.json").write_text(json.dumps({"rule": RULE, "pictures": index}, indent=1))
print(len(index), sum(i["flood_model"] == i["truth"] for i in index), sum(i["gemma4"] == i["truth"] for i in index))
