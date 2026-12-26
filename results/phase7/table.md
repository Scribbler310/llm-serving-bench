# Phase 7 results (2026-12-25)

RX 9070 XT 16 GB, Windows 11. llama.cpp b13468 (ROCm), except Qwen4 on Caldera. Settings and rule: DECISIONS D7.1.

## Tasks: the 13 pilot tasks of Phase 6, one run each

| | Solved | Agent tasks | Exercises | Finished tasks per hour | Tokens per solved task | Time on failed tasks | Lowest free RAM |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Muse Glimmer 1.5 30B IQ3_XXS, low** | **9 of 13** | 3 of 3 | 6 of 10 | **42** | **3,215** | 407 s (53%) | 6.3 GiB |
| Qwen4-35B-A3B 3-bit, low (Phase 6) | **9 of 13** | 3 of 3 | 6 of 10 | 21 | 17,528 | 954 s (63%) | |
| gpt-oss 20B MXFP4, low | 5 of 13 | 2 of 3 | 3 of 10 | 78 | 3,454 | 133 s (58%) | 6.8 GiB |
| Qwen3.5 9B Q4_K_M, coding settings (Phase 6) | 3 of 13 | 2 of 3 | 1 of 10 | 4 | 87,957 | 2,653 s (87%) | |
| gpt-oss 20B "heretic" IQ4_NL, low | 2 of 13 | 2 of 3 | 0 of 10 | 41 | 11,380 | 155 s (89%) | 7.9 GiB |
| Gemma 4 12B UD-Q6_K_XL, thinking on | 4 of 7, stopped early | 2 of 3 | 2 of 4 | 6 | 27,029 | 1,265 s (53%) | 7.6 GiB |

- Tokens per solved task counts every token written, failed tasks included. It was added after the first results were seen and is not part of the decision rule.
- Finished tasks per hour rewards failing fast: stock gpt-oss leads it with 5 of 13 solved. Read it only next to the number solved.
- Failures: 1 run out of steps (Gemma, `jobs-resume`), all others wrong answers. No task ran out of time, and there were no malformed tool calls and no engine errors. One gpt-oss retry contained no code.
- Before the pilot each new model did one other agent task (`shop-coupon`): Glimmer passed in 56 s, Gemma in 348 s, both gpt-oss models failed it.

| Task | Glimmer | Qwen4 | gpt-oss | heretic | Gemma | Qwen3.5 9B |
|---|---|---|---|---|---|---|
| `ledger-subaccount` | pass | pass | pass | pass | pass | pass |
| `jobs-resume` | pass | pass | fail | fail | fail | fail |
| `web-one-pager` | pass | pass | pass | pass | pass | pass |
| `python/food-chain` | pass | pass | fail | fail | pass | fail |
| `python/grep` | pass | pass | fail | fail | fail | fail |
| `python/hangman` | pass | pass | fail | fail | pass | fail |
| `python/paasio` | fail | fail | fail | fail | fail | fail |
| `python/react` | pass | fail | fail | fail | | fail |
| `javascript/alphametics` | fail | pass | pass | fail | | fail |
| `javascript/rest-api` | fail | fail | fail | fail | | fail |
| `javascript/state-of-tic-tac-toe` | fail | pass | fail | fail | | fail |
| `javascript/sum-of-multiples` | pass | pass | pass | fail | | pass |
| `javascript/zipper` | pass | fail | pass | fail | | fail |

## Glimmer against Qwen4: where the time goes

| | Glimmer | Qwen4 |
|---|---:|---:|
| Time on the 7 tasks both solved | 294 s | **187 s** |
| Tokens on those 7 tasks | 10,802 | 14,060 |
| Time on its own 4 failures | **407 s** | 954 s |
| Tokens on its own 4 failures | **15,587** | 101,508 |

Glimmer is not faster at a task both can do. It is ahead because Qwen4 spent 63% of its time on four long attempts that failed.

## Why Glimmer failed four exercises

| Exercise | Tests failed, first try and retry | Cause |
|---|---|---|
| `alphametics` | 7 of 9, 7 of 9 | Hidden format: the text shows `=`, the tests use `==`. With that string changed, the first answer passes 9 of 9 |
| `state-of-tic-tac-toe` | 27 of 27, 27 of 27 | Hidden format: neither the text nor the test output it saw showed a board or the result names. With only the format changed, the second answer passes 27 of 27 |
| `rest-api` | 7 of 9, 3 of 9 | Bug: cancelling a debt updates one side only |
| `paasio` | 24 of 25, 7 of 25 | Bug (counts the bytes offered, not the bytes written) and a hidden convention for `with` |

The patched answers were only used to find the cause; they do not count as solved. Of the solved exercises, 5 of Glimmer's 6 and all 6 of Qwen4's needed the retry with the test output. The exercises therefore partly measure guessing a format the model is not shown.

## Speed and memory: the same 127,000 characters of code, 65,536-token context, median of 3

| | Prompt tokens | First token | Prompt tok/s | Writing tok/s | VRAM at 32K / 64K | Shared memory |
|---|---:|---:|---:|---:|---:|---:|
| gpt-oss 20B MXFP4 (8-bit cache) | 31,824 | 7.1 s | 4,462 | 87 | 12.8 / 13.3 GiB | 0.2 GiB |
| gpt-oss 20B heretic (8-bit cache) | 31,824 | 7.4 s | 4,332 | 112 | 11.7 / 12.2 GiB | 0.2 GiB |
| Qwen3.5 9B | 34,168 | 10.2 s | 3,362 | 82 | 6.2 / 7.2 GiB | 0.2 GiB |
| Muse Glimmer 1.5 30B | 31,994 | 24.4 s | 1,312 | 39 | 11.2 / 11.7 GiB | 0.2 GiB |
| Qwen4-35B-A3B (Caldera, 8-bit cache) | 34,180 | 32.5 s | 1,053 | 104 | not run / 13.9 GiB | 6.1 GiB, by design |
| Gemma 4 12B Q6 | 38,829 | 37.1 s | 1,048 | 45 | 11.4 / 11.9 GiB | 0.2 GiB |

llama.cpp put every layer on the GPU (ROCm0) for all five models; no run fell back to the CPU or to Vulkan. Each context size got a fresh server; the 3 prompts start differently, so none was answered from the cache. Raw data: `probe.jsonl`.
