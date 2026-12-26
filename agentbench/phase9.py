"""Phase 9: Glimmer 1.5 with its image projector. A newer llama.cpp in its own folder and port; the text setup is not touched.

    python -m agentbench.phase9 memory      VRAM, RAM and speed at 32K: text only, then three image sizes
    python -m agentbench.phase9 site        Test A: the live site, and the same views with one problem each
    python -m agentbench.phase9 document    Test C, one private page
    python -m agentbench.phase9 road        Test D, labelled road pictures of road-flood-watch
    python -m agentbench.phase9 card        the document again with the projector on the card

Raw answers go to results/raw/phase9/, which git ignores. Rules and scoring: docs/PLAN-phase9.md.
"""

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from agentbench import phase7
from agentbench.phase7 import GGUF, ROOT, VENDOR

PORT = 18092
MMPROJ = GGUF / "mmproj-Muse-Glimmer-1.5-30B-Q8_0.gguf"
RAW = ROOT / "results" / "raw" / "phase9"
SAMPLING = phase7.MODELS["glimmer"][2]


class Server(phase7.Server):
    """extra=None starts it without the projector."""

    def __init__(self, extra=(), context=32768, label="vision"):
        self.name, self.url = "glimmer", f"http://127.0.0.1:{PORT}"
        self.log = RAW / f"server-{label}.log"
        self.log.parent.mkdir(parents=True, exist_ok=True)
        flags = ["-lv", "4"] if extra is None else ["-lv", "4", "--mmproj", str(MMPROJ), *extra]
        line = phase7.command("glimmer", context, flags)
        line[0] = str(VENDOR / "rocm-vision" / "llama-server.exe")
        line[line.index("--port") + 1] = str(PORT)
        site = ROOT / ".venv-rocm" / "Lib" / "site-packages"
        env = {**os.environ, "PATH": f"{site / '_rocm_sdk_libraries/bin'};{site / '_rocm_sdk_core/bin'};{os.environ['PATH']}"}
        with self.log.open("w") as out:
            self.process = subprocess.Popen(line, stdout=out, stderr=out, env=env)
        for _ in range(120):
            if self.process.poll() is not None:
                sys.exit(f"server stopped while loading, see {self.log}")
            try:
                if json.load(urllib.request.urlopen(self.url + "/health", timeout=2)).get("status") == "ok":
                    return
            except OSError:
                time.sleep(1)
        self.stop()
        sys.exit(f"not ready in time, see {self.log}")


def ask(server, prompt, image=None, max_tokens=6000):
    content = [{"type": "text", "text": prompt}]
    if image:
        kind = "jpeg" if str(image).endswith("jpg") else "png"
        data = base64.b64encode(Path(image).read_bytes()).decode()
        content.insert(0, {"type": "image_url", "image_url": {"url": f"data:image/{kind};base64,{data}"}})
    body = {
        "model": "glimmer",
        "messages": [{"role": "user", "content": content}],
        "max_tokens": max_tokens,
        "cache_prompt": False,
        **SAMPLING,
    }
    seen = server.log.stat().st_size
    start = time.perf_counter()
    request = urllib.request.Request(
        server.url + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    reply = json.load(urllib.request.urlopen(request, timeout=600))
    seconds = time.perf_counter() - start
    log = server.log.read_bytes()[seen:].decode(errors="replace")
    encode = encode_seconds(log)
    choice, timings = reply["choices"][0], reply.get("timings", {})
    return {"answer": choice["message"].get("content") or "", "finish": choice["finish_reason"], "seconds": round(seconds, 1),
            "prompt_tokens": reply["usage"]["prompt_tokens"], "tokens": reply["usage"]["completion_tokens"], "encode_s": encode,
            "prefill_tok_s": round(timings.get("prompt_per_second", 0)), "decode_tok_s": round(timings.get("predicted_per_second", 0), 1)}  # fmt: skip


def encode_seconds(log):
    """Time the projector needed for the picture, from the server's log (minutes.seconds.ms.us at the start of a line)."""
    marks = re.findall(r"^(\d+)\.(\d+)\.(\d+)\.\d+ \w .*(encoding mtmd batch|decoding image batch)", log, re.M)
    at = [(int(m) * 60 + int(s) + int(ms) / 1000, what[:8]) for m, s, ms, what in marks]
    return round(at[1][0] - at[0][0], 1) if len(at) > 1 else None


def lowest_ram():
    lowest = [99.0]

    def watch():
        while True:
            lowest[0] = min(lowest[0], phase7.free_ram())
            time.sleep(0.5)

    threading.Thread(target=watch, daemon=True).start()
    return lowest


def memory_check(only):
    image = RAW / "clean" / "top-desktop.png"
    configs = {
        "text": None,
        "1024": ["--image-max-tokens", "1024"],
        "2048": ["--image-max-tokens", "2048"],
        "4096": ["--image-max-tokens", "4096"],
        "2048-cpu": ["--image-max-tokens", "2048", "--no-mmproj-offload"],
    }
    lowest = lowest_ram()
    for label in only or configs:
        extra = configs[label]
        lowest[0] = 99.0
        with Server(extra, label=f"memory-{label}") as s:
            row = {"config": label, "loaded": phase7.memory(s)}
            row["text_before"] = [ask(s, phase7.coding_prompt(n, 32000), max_tokens=300) for n in (1, 2)]
            if extra:
                row["image"] = [ask(s, "Describe this picture in five sentences.", image, 400) for _ in range(2)]
                row["after_image"] = phase7.memory(s)
                row["text_after"] = [ask(s, phase7.coding_prompt(n, 32000), max_tokens=300) for n in (3, 4)]
            row["lowest_free_ram"] = round(lowest[0], 1)
        with (RAW / "memory.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        for part in ("text_before", "image", "text_after"):
            for r in row.get(part, []):
                print(label, part, {k: v for k, v in r.items() if k != "answer"}, flush=True)
        print(label, row["loaded"], row.get("after_image"), "lowest RAM", row["lowest_free_ram"], flush=True)
        if extra:
            print(row["image"][0]["answer"][:900], flush=True)


SITE = """This is a screenshot of one screen of a personal website, {size}. Audit it for layout problems. Check only these six kinds:
- alignment: elements that should share an edge but do not
- spacing: uneven gaps between elements of the same kind
- label wrapping: a button label that breaks onto more than one line
- contrast: text that is too faint to read on its background
- overlap: elements that cover each other
- overflow: content that runs past the edge of its container or of the screen

The navigation bar at the top and the round chat button float over the page. The screenshot ends where the screen ends, so content cut off at the bottom is normal.
A page can have no problems. Report only what you can see.
Answer with JSON only: {{"findings": [{{"check": "...", "element": "the exact text or name of the element", "problem": "what is wrong, in one sentence"}}]}}. If there is no problem, return an empty list."""

DOCUMENT = """Extract the data from this page. Copy names, dates and numbers exactly as written. Use null, or an empty list, for anything that is not on the page. Answer with JSON only, in this shape:
{"name": "", "location": "", "phone": "", "email": "", "linkedin": "", "github": "", "website": "", "work_authorization": "", "date_of_birth": "", "certifications": [],
 "education": [{"school": "", "degree": "", "gpa": "", "date": ""}],
 "experience": [{"title": "", "company": "", "start": "", "end": ""}],
 "projects": [{"name": "", "tools": []}],
 "numbers": [{"value": "", "what": ""}]}
"numbers" lists every number that appears inside the bullet points, with what it measures."""

ROAD_ANSWER = """\nAnswer with JSON only: {"answer": "clear", "water" or "not sure", "reason": "one sentence on what you see on the road"}."""

CPU = ["--no-mmproj-offload", "--image-max-tokens"]


def found_json(text):
    try:
        return json.loads(text[text.index("{") : text.rindex("}") + 1])
    except ValueError:
        return None


def scored(tokens, jobs, name, place=CPU):
    """jobs: (row, prompt, picture). One server for all of them; stops if free memory falls below 2 GiB."""
    lowest, out = lowest_ram(), RAW / f"{name}.jsonl"
    with Server([*place, str(tokens)], label=name) as s:
        ask(s, "Say hello.", max_tokens=20)
        for row, prompt, picture in jobs:
            r = ask(s, prompt, picture)
            with out.open("a", encoding="utf-8") as f:
                f.write(json.dumps({**row, **r, "json": found_json(r["answer"])}) + "\n")
            if lowest[0] < 2:
                sys.exit(f"stopped: {lowest[0]:.1f} GiB of RAM free")
        used = phase7.memory(s)
    print(f"{name}: {len(jobs)} answers, lowest free RAM {lowest[0]:.1f} GiB, {used}", flush=True)
    with (RAW / "memory-scored.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"name": name, "lowest_free_ram": round(lowest[0], 1), **used}) + "\n")


def site():
    views = json.loads((ROOT / "agentbench" / "phase9_views.json").read_text())
    sizes = {"desktop": "1440 x 900 on a desktop", "mobile": "390 x 844 on a phone"}
    jobs = [({"set": which, "view": v["name"], "size": size, "run": run}, SITE.format(size=text), RAW / which / f"{v['name']}-{size}.png")
            for run in (1, 2) for v in views for size, text in sizes.items() for which in ("clean", "planted")]  # fmt: skip
    scored(2048, jobs, "site")


def document():
    page = RAW / "private" / "resume.png"
    for tokens in (2048, 1024):
        scored(tokens, [({"tokens_limit": tokens, "run": run}, DOCUMENT, page) for run in (1, 2, 3)], f"document-{tokens}")


def card():
    """Not part of the plan: the document again with the projector on the card, to compare speed, memory and answers."""
    scored(
        2048,
        [({"tokens_limit": 2048, "run": run}, DOCUMENT, RAW / "private" / "resume.png") for run in (1, 2, 3)],
        "document-2048-card",
        CPU[1:],
    )


def road():
    index = json.loads((RAW / "private" / "road" / "index.json").read_text())
    jobs = [
        ({**p, "run": run}, index["rule"] + ROAD_ANSWER, RAW / "private" / "road" / f"{p['n']:02}.jpg")
        for run in (1, 2)
        for p in index["pictures"]
    ]
    scored(2048, jobs, "road")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=("memory", "site", "document", "road", "card"))
    p.add_argument("rest", nargs="*")
    a = p.parse_args()
    if a.what == "memory":
        memory_check(a.rest)
    else:
        {"site": site, "document": document, "road": road, "card": card}[a.what]()


if __name__ == "__main__":
    main()
