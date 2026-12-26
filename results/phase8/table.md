# Phase 8 results: tests shown, fresh tasks, two rounds

26 tasks (16 agent tasks, 10 exercises), run 2026-12-25 and 26. Plan and rule, written first: [docs/PLAN-phase8.md](../../docs/PLAN-phase8.md). Numbers from `python -m agentbench.phase8_report` ([summary.json](summary.json)).

## Headline

| | Solved, of 52 runs | Round 1 / 2, of 26 | Agent tasks, of 32 | Exercises, of 20 | Finished tasks per hour | Tokens per solved task | Lowest free RAM |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Glimmer 1.5 30B, `low`** | **50** | 26 / 24 | 30 | 20 | **102** | **1,285** | 8.0 GiB |
| Glimmer 1.5 30B, `medium` | 50 | 25 / 25 | 30 | 20 | 62 | 2,163 | 8.1 GiB |
| Qwen4-35B-A3B 3-bit, `low` | 43 | 18 / 25 | 25 | 18 | 79 | 4,385 | 9.8 GiB |

RAM was measured with Chrome and VS Code open. Tokens written per second of model time, prompt reading included: Glimmer `low` 37, Qwen4 `low` 98 (2.6 times as fast).

Exercises with the tests hidden:

| | Solved, of 20 runs | Finished tasks per hour | Tokens per solved task |
|---|---:|---:|---:|
| Glimmer, `low` | 16 | 53 | 2,565 |
| Qwen4, `low` | 14 | 27 | 15,631 |

## Failure cost

| | Failed runs | Tokens per failed run | Seconds per failed run | Share of all tokens | Share of all time |
|---|---:|---:|---:|---:|---:|
| Glimmer `low` | 2 | 1,888 | 51 | 6% | 6% |
| Glimmer `medium` | 2 | 2,587 | 68 | 5% | 5% |
| Qwen4 `low` | 9 | 8,831 | 86 | 42% | 39% |
| Glimmer `low`, tests hidden | 4 | 2,388 | 63 | 23% | 23% |
| Qwen4 `low`, tests hidden | 6 | 11,646 | 105 | 32% | 34% |

## Differences

Tasks solved per round, first minus second. The interval is a 95% bootstrap over tasks.

| | Difference | Interval | Runs both solved | Tokens on those | Seconds on those |
|---|---:|---:|---:|---:|---:|
| Glimmer `medium` minus `low` | 0.0 of 26 | -1.5 to 1.5 | 49 | 98,624 against 58,965 | 2,639 against 1,616 |
| Glimmer `low` minus Qwen4 `low` | 3.5 of 26 | 1.5 to 6.0 | 42 | 41,015 against 107,914 | 1,146 against 1,175 |
| Glimmer, tests shown minus hidden | 2.0 of 10 | 0.0 to 5.0 | 16 | 23,454 against 31,491 | 629 against 834 |
| Qwen4, tests shown minus hidden | 2.0 of 10 | -0.5 to 4.5 | 12 | 60,946 against 137,833 | 510 against 1,151 |

The interval covers which tasks were drawn, not how much a model varies between rounds. Qwen4 moved by 7 tasks from round 1 to round 2 with identical settings, so the 3.5 is less certain than its interval suggests: round 1 alone gives 8 in Glimmer's favour, round 2 alone gives 1 in Qwen4's.

## First try or retry (exercises)

| | First try | After the retry | Failed |
|---|---:|---:|---:|
| Glimmer `low` | 18 | 2 | 0 |
| Glimmer `medium` | 18 | 2 | 0 |
| Qwen4 `low` | 13 | 5 | 2 |
| Glimmer `low`, tests hidden | 1 | 15 | 4 |
| Qwen4 `low`, tests hidden | 0 | 14 | 6 |

## Why runs failed

No malformed tool calls, engine errors, timeouts or endless replies in 196 runs. Every failed run with its reason: [failures.json](failures.json).

| | Real bug | Hidden format |
|---|---:|---:|
| Glimmer `low` | 2 | 0 |
| Glimmer `medium` | 2 | 0 |
| Qwen4 `low` | 9 | 0 |
| Glimmer `low`, tests hidden | 2 | 2 |
| Qwen4 `low`, tests hidden | 2 | 4 |

- **Hidden format** was given only where changing names, messages, the form of the input or the form of the output made the saved answer pass every test. The six changes are in [patches/](patches/). They do not change a score.
- **Real bug** includes 6 runs where the task was to write tests and the tests missed a case. `shop-test-tiers` accounts for 4 of them, 3 through one narrow edge: a quantity below 1 with a tier that would still match.
- The three `parallel-letter-frequency` failures count only a to z. Accepting other letters changes what the code does, not its format, so they are labelled as bugs, although the task text does not mention such letters.
