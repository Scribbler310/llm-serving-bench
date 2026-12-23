# Phase 6 plan: can a 16 GB card run a useful coding agent?

Status: **stopped after the pilot**, 2026-12-23. Stages 6.0 to 6.3 are done, 6.4 was not run. Each stage ends with a stop for approval.

Changed 2026-12-23: only the 4-bit pack is tested first. The 3-bit pack is the fallback if 4-bit does not fit in memory or runs too slowly.

## Question

On one RX 9070 XT (16 GB) with 32 GB of RAM:

1. How many coding tasks does each local model finish, checked by tests?
2. How long does each finished task take?
3. Does the 4-bit pack run reliably with 32 GB of RAM on Windows?

Phases 1 to 5 measured tokens per second. A fast model that gets the task wrong is not useful, so the main result here is **finished tasks per hour**, reported next to the pass rate.

## Why now

[Caldera](https://github.com/yassinsolim/caldera) is a port of the Basalt engine to AMD cards. It runs Qwen4-35B-A3B, a mixture-of-experts model with 35B parameters and about 3B active per token. Its author publishes these numbers for this card, measured on Linux (read 2026-12-23):

| Engine and pack | Prompt tok/s at 16K | Generation tok/s, chat to structured text |
|---|---|---|
| Caldera, 3-bit (STQ 3.0 bpw) | 5,886 | 155 to 307 |
| Caldera, 4-bit (NVFP4), experts partly in RAM | 7,657 | 142 to 295 |
| llama.cpp, 3-bit GGUF, same model | 199 | 57 |

These are the author's figures, not ours. The published quality figure is next-token agreement with the original model: 93.7% at 4-bit against 91.2% at 3-bit. I found no coding or agent score for either pack.

## What gets compared

| | Model | Engine | On disk? | Why |
|---|---|---|---|---|
| A | `qwen3.5:9b` Q4_K_M | llama.cpp b13468 | yes | Baseline, already measured in Phase 2 |
| B | `gemma4:26b` Q4_K_M | llama.cpp b13468, partly on the CPU | yes | Strongest installed model on Terminal-Bench 2.1 (39.0%, Artificial Analysis) |
| C | Qwen4-35B-A3B, 4-bit (NVFP4) | Caldera | **32.0 GiB download** | The candidate |
| Fallback | Qwen4-35B-A3B, 3-bit (STQ 3.0 bpw) | Caldera | 26.6 GiB download | Only if C fails, see below |

This compares whole setups, model and engine together, because that is the choice a user has.

**When the 3-bit fallback is used:** C does not load, runs out of memory, leaves less than 2 GB of RAM free, or generates below 60 tok/s on ordinary text. Below that it would be slower than the 9B (93 tok/s) by enough to lose its point. A poor pass rate is not a reason to switch: 3-bit has lower agreement with the original model, so it should not do better.

## Memory, the main risk

| | GiB |
|---|---|
| Expert weights copied to RAM | 17.2 |
| RAM in use on a 16 GB NVIDIA machine with this pack (Basalt, headless Linux, whole system) | 27.1 |
| This machine, total | 31.4 |
| This machine, free on 2026-12-23 with Chrome, VS Code, Discord and Steam open | 10.8 |

What stage 6.0 found in the code and docs:

- The engine keeps a full copy of the experts in RAM and leaves 2 GiB free for the system by default (`--ram-reserve-mib`).
- `--mmap-experts` reads them from the SSD file instead of copying them. The docs call it "Flash-Next only", but the option sits in the code both models share. Whether it works for this model has to be tried.
- Windows limits how much RAM a GPU program can lock, by default to half (about 15.7 GiB here, less than the experts need). A community run on Windows with another model hit this limit; it still ran, but slower.
- WSL2 gets half of the RAM by default. The 4-bit pack does not fit in that, so the container route would need most of the machine's memory given to WSL2.

Runs therefore need a freshly started PC with other programs closed. That is acceptable for a benchmark and a real drawback for daily use, so the write-up reports it.

## Tasks

**Set 1, single edits (82 tasks).** The Python (34) and JavaScript (48) exercises from the [Aider polyglot benchmark](https://github.com/Aider-AI/polyglot-benchmark). The model gets the exercise and its file, and one retry after seeing the test output. Public and well known, so results can be checked against other people's. JavaScript `ledger` is left out: it is a refactoring exercise that ships working, so its tests pass without any change. The models may have seen these exercises in training, which is why there is a second set.

**Set 2, agent tasks (20 tasks, written for this project).** Small repositories where the model must find the right file, edit it and run the tests: 8 bug fixes, 6 small features, 3 refactors with behaviour unchanged, 3 "write the missing test". Each has hidden tests that the model never sees. Before any model runs, every task must fail its hidden tests untouched and pass them with a reference solution.

The agent is a small loop in this repository with four tools: list files, read a file, replace text, run tests. Limits per task: 30 steps, 10 minutes, 64K tokens of context. A small loop of our own keeps the prompt identical for every model and makes failures easy to classify.

## Rules that keep it fair

- The task list, prompts, limits and decision rule are committed before the first scored run.
- Same prompts, tools and limits for all three. Each model uses its own chat template and the sampling its publisher recommends, both recorded.
- Set 1 runs once per model. Set 2 runs three times, because agent runs vary.
- Thinking on for every model. For Qwen4, effort is `low` in the main run: Artificial Analysis reports about the same Terminal-Bench 4.1 score at `low` (11.6%) as at `high` (11.1%). Set 2 is repeated once at `xhigh` (reported 21.2%).
- One request at a time, other GPU programs closed, Ollama idle, model warmed up before timing.
- Every failure is labelled: wrong answer, broken tool call, loop, out of time, out of context, or engine error. Engine errors are reported, not quietly rerun.

## What gets measured

| Measure | Note |
|---|---|
| Pass rate, Sets 1 and 2 separately | With 95% intervals; for Set 2, intervals resample tasks, not runs |
| **Finished tasks per hour** | Passed tasks divided by total time, failures included |
| Median time per finished task | |
| Tokens generated per task | Thinking tokens counted separately |
| Generation and prompt tok/s, prompt cache reuse | From the server, during the real tasks |
| Peak VRAM and system RAM | Exporter from Phase 4 |

**What this can and cannot show.** On 82 paired tasks, if two models disagree on about 30% of them, the 95% margin on the difference is about 12 points. On 20 agent tasks it is about 24 points before the repeats. Set 2 can therefore show a large gap, not a small one, and the write-up must say so.

## Decision rule, fixed in advance

- **Recommend Caldera with 4-bit** if it beats A and B on Set 1 with an interval that excludes zero, finishes more tasks per hour on Set 2, and has engine errors on fewer than 2% of tasks.
- If the fallback replaced C, the same rule applies to the 3-bit pack, and the write-up says why 4-bit was dropped.
- **Otherwise** `qwen3.5:9b` stays the recommendation, and the result is published as it is.

## Stages

| Stage | What happens | Needs approval first | Stop if |
|---|---|---|---|
| 6.0 Read the engine | **Done**, see below | nothing | |
| 6.1a Free RAM check | Restart, close everything, measure free RAM | nothing | Less than 22 GiB free: go to the 3-bit fallback without downloading 32 GiB |
| 6.1b Build and load | Build Caldera, load the 4-bit pack, generate correct text, check speed and memory with a short and a 64K prompt | system installs (below) and the 32.0 GiB download | A fallback condition above is met |
| 6.2 Tasks and harness | Write Set 2, the agent loop and the sandbox, with unit tests | nothing; no GPU | A task fails its own before and after check |
| 6.3 Pilot | 10 tasks from Set 1 and 3 from Set 2, models A and C. Fix harness bugs only | nothing | The harness, not the model, causes failures |
| 6.4 Full run | A, B and C on everything | nothing | Engine errors above 10% |
| 6.5 Write-up | README section, charts, GUIDE and Troubleshooting entries | the push to GitHub | |

**GPU time.** Set 1 at 83 tasks, up to two attempts and an assumed 4,000 tokens per attempt is about 660,000 tokens: about 2 hours for A at the 93 tok/s measured in Phase 2, and about 1.3 hours for C if the author's 142 tok/s holds. Set 2's hard limit is 20 tasks x 3 runs x 10 minutes, so 10 hours per model at worst. The pilot replaces these estimates.

The 22 GiB limit is an estimate: 17.2 for the experts, 2 kept free, and about 3 for buffers and the server. Stage 6.1b replaces it with a measurement.

## Decision needed: build natively on Windows

Caldera has no prebuilt releases, so it has to be compiled. The first draft suggested trying the ROCm container from Phase 3 first. With the 4-bit pack that no longer makes sense, because of the WSL2 memory limit.

**Recommendation:** build natively on Windows. A and B already run there, and the published figures for this card are from Linux, so Windows numbers would be new. It needs these system installs, each to be approved first:

- AMD HIP SDK for Windows
- Visual Studio 2022 Build Tools (C++)
- CMake 3.30 or newer, and Ninja

Two Windows build problems were reported to the project and closed, so this step may take some fixing.

## Stage 6.0: what the source review found

Commit `52bef0b1751db3b2adfcc7ad9a484d63db241ffb` (2026-12-22), in `vendor/caldera-src` (gitignored). This was a targeted search of the source for network use, process launching, listening addresses, bundled binaries and build scripts. It was not a line-by-line audit of 44 MB of code.

- No telemetry, and no code found that sends data out. The server can fetch an image when a request gives it an image address; this benchmark sends text only.
- The server listens on 127.0.0.1 unless told otherwise. The project's own Docker image uses 0.0.0.0, and we do not use that image.
- No compiled binaries in the repository. Running programs from the code is limited to starting its own engine and helper processes.
- The CMake files download nothing. Python packages are pinned to exact versions, without hashes.
- The Windows installer script suggests installing `uv` by running a script from the web. Not needed, and we will not use that installer.

## Stage 6.1: first runs of the 4-bit pack (2026-12-23)

Built natively on Windows from the pinned commit: HIP SDK 7.1, Clang 21, Ninja, `gfx1201` and `qwen4exp` only, 117 s, no source changes. Driver unchanged (32.0.32029.2010). Pack checksum matches Hugging Face.

One run per setting, thinking off, temperature 0, 81,920-token context, `--kv int8`. About 21 GiB of RAM was free before each start, with VS Code open and no browser. RAM and CPU are for the whole PC.

| Setting | Chat tok/s | Code tok/s | Lowest free RAM, chat and code | CPU, chat and code | 65,687-token prompt |
|---|---|---|---|---|---|
| Defaults (`--resident-experts`) | 123 | 167 | 2.8 GiB | 69% | 30.5 s, 2.5 GiB free |
| + `--pool-workers 8` | 123 | 172 | 2.8 GiB | 41% | not run |
| + `--pool-workers 4 --resident-budget-gib 7` | 122 | 168 | 8.5 GiB | 25% | 33.1 s, 3.1 GiB free, CPU 70% |

- It works: correct arithmetic, working-looking code (not executed), and it found a code hidden in the long prompt.
- 61% of the expert weights stay in VRAM and 39% (6.5 GiB) in RAM. By default the engine also fills free RAM with about 6 GiB of extra copies that speed up long prompts. The budget turns those off.
- In total it takes about 12.5 GiB of RAM in normal use with the budget, more while reading a long prompt.
- Prompt reading is about 2,000 tok/s, against 7,657 in the author's Linux figure at 16K.

### The 3-bit pack, same test

The 4-bit pack fits, but not next to normal programs: 10.8 GiB of RAM was free with Chrome, Discord and Steam open, and it takes 12.5. So the fallback was downloaded and tested the same way (`Qwen4-35B-A3B-STQ-3.000bpw-16GB.basalt`, checksum matches).

| Setting | Chat tok/s | Code tok/s | Lowest free RAM, chat and code | CPU, chat and code | 65,687-token prompt |
|---|---|---|---|---|---|
| 4-bit, 4 workers, 7 GiB budget (from above) | 122 | 168 | 8.5 GiB | 25% | 33.1 s, 3.1 GiB free, CPU 70% |
| 3-bit, 4 workers, 7 GiB budget | 122 | 175 | 9.2 GiB | 25% | 31.8 s, 9.0 GiB free, CPU 56% |
| **3-bit, 2 workers, 1.2 GiB budget** | **133** | **178** | **14.8 GiB** | **17%** | 34.0 s, 8.9 GiB free, CPU 67% |

- 91% of the expert weights stay in VRAM; only 1 GiB has to be in RAM.
- It takes about 6.2 GiB of RAM in normal use, half of the 4-bit pack, and about 12 GiB for the 34 s it takes to read a very long prompt.
- Same three correct answers. Quality has not been compared yet: that is what Sets 1 and 2 are for.
- With Chrome, VS Code, Discord, AMD Software and NordVPN open (16.4 GiB free before the start), same settings: 119 tok/s chat, 153 tok/s code, lowest free RAM 10.1 GiB, CPU 17%. The long prompt took 34.2 s with 6.0 GiB free and CPU 69%.

**Decision (2026-12-23):** the 3-bit pack with 2 workers and a 1.2 GiB budget is candidate C. The rule was at least 6 GiB of RAM free with normal programs open, at least 60 tok/s, and a CPU that leaves other programs usable. The 4-bit pack is kept as a comparison, to measure what 3-bit costs on tasks; it runs with other programs closed.

### Problems on the way

| Problem | How found | Fix |
|---|---|---|
| AMD installer stopped with error 202, Windows Update in progress | Its error window; the registry showed a restart pending | Restart, then run it again |
| The HIP SDK in the 26.Q1 package is 7.1, not 7.2 as first assumed | Install folder after setup | None needed, Caldera asks for 7.x |
| AMD's silent install always includes the display driver | AMD's install documentation | Installed through its window, driver set to not install |
| `.cmd` files not found when called by name from Git Bash | "not recognized as an internal or external command" | Call them as `.\\name.cmd` |

## Stage 6.2: tasks and harness (2026-12-23)

Built in `agentbench/`:

| File | What it does |
|---|---|
| `tasks.py`, `repos/` | The 20 agent tasks on five small codebases, with hidden tests and reference solutions |
| `polyglot.py` | The 82 exercises; needs the benchmark cloned to `data/polyglot` at commit `7e0611e` |
| `agent.py` | The agent loop, its four tools and the failure labels |
| `workspace.py` | Builds a task and scores it on a copy, with the original visible tests put back |
| `sandbox.py`, `Dockerfile` | Runs code without network, as an unprivileged user, on a read-only mount, with memory and time limits |
| `run.py` | Runs a model on a set, continues where it stopped |
| `verify.py` | Checks all of the above before any model runs |

- `python -m agentbench.verify`: every task and exercise fails untouched and passes with its reference solution, inside the sandbox; network, disk, user, memory and time limits hold.
- "Write the tests" tasks are scored by whether the tests pass on correct code and catch 5 to 7 broken versions of it.
- 39 unit tests, including attempts to weaken the visible tests, to add a `conftest.py` that hides failures, and to read files outside the project.
- Smoke test with candidate C (thinking `low`): 3 of 3 agent tasks passed in 20, 26 and 49 s, no broken tool calls, 91% of prompt tokens came from the cache. This shows that the harness works, not how good the model is. Results deleted; these tasks are run again in the scored run.

For the pilot to settle: on a Set 1 exercise the model was still thinking after 5,300 tokens when the smoke test was stopped, so the 8,192-token limit per reply may be too low.

| Problem | How found | Fix |
|---|---|---|
| Two tasks did not check out: an edit that could not be undone, and a reference test that missed a broken version | The before and after check | Corrected both |
| JavaScript `ledger` passes without any change | `agentbench.verify` | Excluded |
| Docker Desktop did not start, silently | No Docker process running | It is installed per user, under `%LOCALAPPDATA%\Programs\DockerDesktop` |
| Caldera did not start: `--config: cannot read` | Its log | Git Bash changed the path; started from Python instead |
| With no server, every task was recorded as an engine error | The same failed start | The run now stops when nothing answers at the address |
| Docker held 7.3 GiB of RAM after the image build | Process list | Cleared the file cache of its virtual machine; to be checked before each run |

## Stage 6.3: pilot results (2026-12-23)

13 tasks, drawn with a fixed seed before the first run: 10 from Set 1 and 3 from Set 2. One run per task.

| | Qwen4-35B-A3B 3-bit, Caldera, thinking `low` | Qwen3.5 9B, llama.cpp, coding settings | Qwen3.5 9B, general settings |
|---|---|---|---|
| Agent tasks (Set 2) | **3 of 3** | 2 of 3 | 2 of 3 |
| Exercises (Set 1) | **6 of 10** | 1 of 10 | 2 of 9 |
| Total | **9 of 13** | 3 of 13 | 4 of 12 |
| Time | 25 min | 51 min | 27 min |
| Finished tasks per hour | **21** | 4 | 9 |
| Time for the 3 agent tasks | **81 s** | 608 s | 355 s |

The 9B solved no task that the 3-bit model did not solve. With the coding settings it solved 6 fewer (exact McNemar test, p = 0.03), with the general settings 5 fewer of 12 (p = 0.06).

Settings for the 9B are the two its publisher recommends: temperature 0.6 for coding, or temperature 1.0 with a presence penalty of 1.5. With the first, 4 tasks had a reply that never ended (one line repeated 962 times); with the second none did. The last exercise (`javascript/zipper`) was not run with the general settings; both other columns failed it.

**Stopped here (2026-12-23, decided by the user).** The full run (stage 6.4) was not done: the pilot answers which model to use on this machine. What it does not answer: the pass rates themselves, which 13 tasks give only roughly; `gemma4:26b`; and what 3-bit costs against 4-bit on tasks. The decision rule above asked for the full sets, so this is a choice for daily use, not the planned benchmark result.

| Problem | How found | Fix |
|---|---|---|
| The model could not create files: the tool needed an empty text argument | Transcript of a failed task: ten attempts, then a workaround | Separate `create_file` tool; the three agent tasks were run again |
| Second attempts refused as "out of context" | Two exercises failed the same way; Caldera's error text | The reply limit now shrinks with the prompt; the two exercises were run again |
| The 9B ran on the CPU at 14 tok/s, and an hour of results was useless | Tasks timing out without one finished reply, then the server log | Known from GUIDE 1.1: hipBLAS and rocBLAS have to be on `PATH`. The start now names the GPU and refuses to run below 60 tok/s |
| The Phase 3 Kubernetes node started with Docker and used RAM | `docker ps` | Stopped, restart policy set to `no` |
| A stop command killed its own shell | Exit code 15 | `vendor/stop.py` matches Python processes and model servers only |

## Safety

- Caldera was created on 2026-12-14 by a single maintainer and has about 40 stars. It is pinned to one reviewed commit, runs without administrator rights, and listens on 127.0.0.1 only.
- Code written by the models runs in a throwaway Docker container with no network, no access to the rest of the disk, and memory and time limits.
- Model files are checked against the SHA-256 on their Hugging Face pages.
- Existing models, projects and Ollama are not touched.

## What it adds to the portfolio

- Finished coding tasks on a consumer AMD card, for a model larger than its memory.
- An agent loop with sandboxed execution, hidden tests and a decision rule set before the results.
- Independent numbers for a new engine, whichever way they come out.

## Sources

Read 2026-12-23:

- Caldera: [README](https://github.com/yassinsolim/caldera), [comparison with llama.cpp](https://github.com/yassinsolim/caldera/blob/main/docs/benchmarks/vs-llamacpp.md), [quality of the packs](https://github.com/yassinsolim/caldera/blob/main/docs/precision/qwen4-35b-a3b.md)
- [Basalt's page for Qwen4-35B-A3B](https://github.com/jesdga95/basalt/blob/main/docs/models/qwen4-35b-a3b.md), for pack sizes
- [local-llm-lab](https://github.com/youpi0214/local-llm-lab), the 16 GB NVIDIA setup with the 4-bit pack
- Terminal-Bench scores from Artificial Analysis, as listed by OpenRouter: [Gemma 4 26B against Qwen4 35B](https://openrouter.ai/compare/google/gemma-4-26b-a4b-it/qwen/qwen4-35b-a3b). Seen in search results, not read on the page; check before quoting them in the README
- [Aider polyglot benchmark](https://github.com/Aider-AI/polyglot-benchmark)
