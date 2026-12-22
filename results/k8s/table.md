| Setup | 1 user: tok/s (vs native) | 4 users: tok/s (vs native) | 8 users: tok/s (vs native) | 16 users: tok/s (vs native) | 16 users: p95 latency |
|---|---:|---:|---:|---:|---:|
| Native Windows (Phase 2) | 156 | 439 | 729 | 1,061 | 2.03 s |
| Docker container, /dev/dxg | 132 (-15%) | 328 (-25%) | 504 (-31%) | 716 (-32%) | 3.34 s |
| kind pod, direct | 132 (-15%) | 327 (-25%) | 516 (-29%) | 710 (-33%) | 3.32 s |
| kind pod, through gateway | 133 (-14%) | 329 (-25%) | 514 (-30%) | 720 (-32%) | 3.25 s |

128-token answers, Qwen3-4B-Instruct-2507 Q4_K_M, llama.cpp b13468 (ROCm), 16 slots x 2,048 tokens, one fresh server per level. Errors: 0 in every run.
