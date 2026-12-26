"""Phase 7: starts one model at a time and measures it, with the Phase 6 tasks and harness unchanged.

    python -m agentbench.phase7 probe glimmer     memory at 32K and 64K, 32K-token prompt, one line per run
    python -m agentbench.phase7 smoke glimmer     one agent task outside the pilot, to check tool calls
    python -m agentbench.phase7 pilot glimmer     the 13 pilot tasks of Phase 6, one run each

Results go to results/phase7/ (probe) and results/agentbench/ (tasks). Rule and settings: DECISIONS D7.1.
"""

import argparse
import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent.parent
GGUF = ROOT / "models" / "gguf"
BLOBS = Path.home() / ".ollama" / "models" / "blobs"
VENDOR = ROOT / "vendor"
PORT = 18091
CALDERA_PORT = 18090
AGENT_TASKS = ["jobs-resume", "ledger-subaccount", "web-one-pager"]
EXERCISES = (
    "javascript/alphametics javascript/rest-api javascript/state-of-tic-tac-toe javascript/sum-of-multiples javascript/zipper "
    "python/food-chain python/grep python/hangman python/paasio python/react"
).split()
SMOKE_TASK = "shop-coupon"
# The stock Ollama file has no chat template, so both gpt-oss models get the one that ships with llama.cpp.
# With a 16-bit cache the stock model spills 1.7 GiB into normal memory at 64K and drops to 39 tok/s; an 8-bit cache is also what Qwen4 uses.
OSS = ["--chat-template-file", str(VENDOR / "src/models/templates/openai-gpt-oss-120b.jinja"), "-ctk", "q8_0", "-ctv", "q8_0"]
OSS_SAMPLING = {"reasoning_effort": "low", "temperature": 1.0, "top_p": 1.0, "top_k": 0, "min_p": 0.0}
SAMPLING_64 = {"temperature": 1.0, "top_p": 0.95, "top_k": 64, "min_p": 0.0}

MODELS = {
    "glimmer": (GGUF / "Muse-Glimmer-1.5-30B-IQ3_XXS.gguf", [], {"reasoning_effort": "low", **SAMPLING_64}),
    "gemma": (GGUF / "gemma-4-12b-it-UD-Q6_K_XL.gguf", [], {"chat_template_kwargs": {"enable_thinking": True}, **SAMPLING_64}),
    "gptoss": (BLOBS / "sha256-8ecb5d4ad6172c63f9cbf1a07a04e525985a8a11a6e516da02b674c4010de716", OSS, OSS_SAMPLING),
    "heretic": (BLOBS / "sha256-fed72782bd0ae75c50734dcf044c88cc4cd9ed72b5fa091eda8ed9360e223a63", OSS, OSS_SAMPLING),
    "qwen9b": (
        BLOBS / "sha256-02d45dc1cf451ba2475ac33b301c2dd8f985abe4c182ce04a1f2f5bf0260278d",
        [],
        {"chat_template_kwargs": {"enable_thinking": True}, "temperature": 0.6, "top_p": 0.95, "top_k": 20, "min_p": 0.0},
    ),
    "qwen4": (None, [], {"reasoning_effort": "low", "temperature": 1.0, "top_p": 0.95, "top_k": 20}),  # Caldera
}


def command(name, context, extra=()):
    # -ctxcp: the default keeps 32 copies of the sliding-window cache in normal memory, about 15 GiB for Gemma.
    path, flags, _ = MODELS[name]
    return [
        str(VENDOR / "rocm" / "llama-server.exe"), "-m", str(path), "-dev", "ROCm0", "-ngl", "99", "-fa", "on", "--fit", "off", "--cache-ram", "0", "-ctxcp", "4",
        "-c", str(context), "-np", "1", "--jinja", "--host", "127.0.0.1", "--port", str(PORT), *flags, *extra,
    ]  # fmt: skip


class Server:
    def __init__(self, name, context=65536, extra=()):
        self.name, self.port = name, CALDERA_PORT if name == "qwen4" else PORT
        self.url = f"http://127.0.0.1:{self.port}"
        self.log = ROOT / "results" / "raw" / "phase7" / f"{name}-{context}.log"
        self.log.parent.mkdir(parents=True, exist_ok=True)
        if name == "qwen4":
            subprocess.run([sys.executable, str(VENDOR / "serve.py"), "cfg-c.json", "phase7-qwen4.log"], check=True)
            return
        # The ROCm build finds hipBLAS and rocBLAS on PATH; without them it runs on the CPU and says nothing (GUIDE 1.1).
        site = ROOT / ".venv-rocm" / "Lib" / "site-packages"
        env = {**os.environ, "PATH": f"{site / '_rocm_sdk_libraries/bin'};{site / '_rocm_sdk_core/bin'};{os.environ['PATH']}"}
        with self.log.open("w") as out:
            self.process = subprocess.Popen(command(name, context, extra), stdout=out, stderr=out, env=env)
        for _ in range(180):
            if self.process.poll() is not None:
                sys.exit(f"{name}: server stopped while loading, see {self.log}")
            try:
                if json.load(urllib.request.urlopen(self.url + "/health", timeout=2)).get("status") == "ok":
                    return
            except OSError:
                time.sleep(1)
        self.stop()
        sys.exit(f"{name}: not ready in time, see {self.log}")

    def stop(self):
        if self.name == "qwen4":
            subprocess.run(["taskkill", "/IM", "basalt.exe", "/F"], capture_output=True)
        else:
            self.process.kill()
            self.process.wait()
        time.sleep(4)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.stop()


def free_ram():
    """GiB of normal memory available on Windows."""
    status = (ctypes.c_ulonglong * 8)()
    ctypes.c_ulong.from_buffer(status).value = 64
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status[2] / 2**30


def memory(server):
    """GiB on the card and in shared (normal) memory for the server, and on the card for everything."""
    image = "basalt" if server.name == "qwen4" else "llama-server"
    script = (
        f"$ids=(Get-Process {image}).Id; $o=@{{}}; foreach($k in 'Dedicated','Shared'){{ $s=(Get-Counter \"\\GPU Process Memory(*)\\$k Usage\").CounterSamples |"
        ' Where-Object { $n=$_.InstanceName; $ids | Where-Object { $n -like "pid_${_}_*" } }; $o[$k]=[math]::Round(($s|Measure-Object CookedValue -Sum).Sum/1GB,2) };'
        " $o['All']=[math]::Round(((Get-Counter '\\GPU Adapter Memory(*)\\Dedicated Usage').CounterSamples|Measure-Object CookedValue -Sum).Sum/1GB,2);"
        " $o['FreeRam']=[math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory/1MB,1); $o|ConvertTo-Json -Compress"
    )
    return json.loads(
        subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True, check=True).stdout
    )


def coding_prompt(run, characters):
    """The same code for every model. The first line differs per run, so no server can reuse the previous prompt."""
    files = sorted((ROOT / "data" / "polyglot" / "python" / "exercises" / "practice").glob("*/*.py"))
    code = "\n\n".join(f"FILE: {f.parent.name}/{f.name}\n{f.read_text(encoding='utf-8')}" for f in files)[:characters]
    return f"Review {run}. Read this code base.\n\n{code}\n\nWrite a Python function that merges overlapping intervals, with pytest tests. Code only."


def stream(server, prompt, max_tokens=400):
    body = {"model": server.name, "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens, "stream": True,
            "stream_options": {"include_usage": True}, **MODELS[server.name][2]}  # fmt: skip
    request = urllib.request.Request(
        server.url + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    start, first, last, usage = time.perf_counter(), None, None, {}
    with urllib.request.urlopen(request, timeout=300) as reply:
        for line in reply:
            if not line.startswith(b"data: {"):
                continue
            data = json.loads(line[6:])
            usage = data.get("usage") or usage
            if any(c["delta"].get(k) for c in data.get("choices", []) for k in ("content", "reasoning_content", "reasoning")):
                last = time.perf_counter()
                first = first or last
    ttft, tokens = first - start, usage["completion_tokens"]
    return {"prompt_tokens": usage["prompt_tokens"], "ttft_s": round(ttft, 2), "prefill_tok_s": round(usage["prompt_tokens"] / ttft),
            "completion_tokens": tokens, "decode_tok_s": round((tokens - 1) / max(last - first, 1e-6), 1)}  # fmt: skip


def probe(name, characters):
    out = ROOT / "results" / "phase7" / "probe.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)

    def save(row):
        row = {"model": name, **row, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        print(json.dumps(row), flush=True)
        with out.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row) + "\n")

    for context in (65536,) if name == "qwen4" else (32768, 65536):
        with Server(name, context, ("-lv", "4")) as server:
            stream(server, "Say hello.", 20)
            save({"kind": "load", "context": context, **memory(server)})
            if server.name != "qwen4":
                log = server.log.read_text(encoding="utf-8", errors="replace")
                layers = re.search(r"offloaded (\d+)/(\d+) layers", log)
                print("layers on the GPU:", layers.group(0) if layers else "NOT FOUND IN LOG", flush=True)
            if context == 65536:
                for run in (1, 2, 3):
                    save({"kind": "prompt32k", "context": context, "run": run, **stream(server, coding_prompt(run, characters))})
                save({"kind": "after32k", "context": context, **memory(server)})


def tasks(name, label, agent_tasks, exercises, floor):
    lowest, going, server = [99.0], [True], []

    def watch():
        while going[0]:
            free = free_ram()
            lowest[0] = min(lowest[0], free)
            if free < 2 and server:
                print(f"STOPPED: only {free:.1f} GiB of RAM free", flush=True)
                server[0].stop()
                os._exit(3)
            time.sleep(1)

    threading.Thread(target=watch, daemon=True).start()
    with Server(name) as running:
        server.append(running)
        speed = stream(running, "Count from 1 to 100.", 200)["decode_tok_s"]
        print(f"speed check: {speed} tok/s", flush=True)
        if speed < floor:
            sys.exit(f"below {floor} tok/s: not on the GPU?")
        for which, only, more in ((2, agent_tasks, ["--repeats", "1"]), (1, exercises, [])):
            if only:
                start = time.time()
                subprocess.run([sys.executable, "-m", "agentbench.run", "--label", label, "--url", running.url, "--model", name,
                                "--extra", json.dumps(MODELS[name][2]), "--set", str(which), *more, "--only", *only], cwd=ROOT, check=False)  # fmt: skip
                print(
                    f"== {label} set {which}: {time.time() - start:.0f}s, lowest free RAM {lowest[0]:.1f} GiB, {memory(running)}",
                    flush=True,
                )
    going[0] = False


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=("probe", "smoke", "pilot"))
    p.add_argument("model", choices=MODELS)
    p.add_argument("--characters", type=int, default=127_000, help="length of the probe's code, about 32K tokens")
    p.add_argument("--floor", type=float, default=25, help="stop below this many tok/s")
    a = p.parse_args()
    if a.what == "probe":
        probe(a.model, a.characters)
    elif a.what == "smoke":
        tasks(a.model, f"p7-smoke-{a.model}", [SMOKE_TASK], [], a.floor)
    else:
        tasks(a.model, f"p7-{a.model}", AGENT_TASKS, EXERCISES, a.floor)


if __name__ == "__main__":
    main()
