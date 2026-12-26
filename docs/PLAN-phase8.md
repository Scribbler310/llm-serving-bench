# Phase 8 plan: thinking effort on fresh tasks, with visible tests

Status: **done** 2026-12-26, approved 2026-12-25. Outcome: [DECISIONS D8.1](DECISIONS.md). Written before the gpt-oss results of Phase 7 were known; they (5 and 2 of 13) change nothing below.

## Why

In the Phase 7 pilot, Muse Glimmer 1.5 (thinking `low`) and Qwen4-35B-A3B (`low`) both solved 9 of 13 tasks. Reading Glimmer's four failures showed that the exercises partly measure something else than coding:

- **Two were format guesses, not coding errors.** `alphametics` failed because the task text shows `=` and the hidden tests use `==`; with that one string changed, the first answer passes 9 of 9 tests. `state-of-tic-tac-toe` never saw what a board or a result looks like; with only the format changed, its second answer passes 27 of 27.
- **Two had real bugs:** `rest-api`, and `paasio` (which also had a hidden convention).
- **The retry carried most passes.** 5 of Glimmer's 6 solved exercises and all 6 of Qwen4's failed first and passed after seeing the test output.

In the agent tasks the model can read the project's tests, as in real work.

## Questions

1. With tests visible, which setup should be the daily model: Glimmer or Qwen4?
2. Does `medium` thinking solve more than `low` for Glimmer, and what does it cost?
3. How much of an exercise score is guessing the hidden format?

## Tasks: fresh ones only

- **16 agent tasks** (Set 2), all that were in neither the pilot nor the Phase 7 check: `ledger-new-year`, `ledger-void`, `ledger-test-split`, `jobs-skip-chain`, `jobs-only`, `jobs-one-summary`, `search-stale-text`, `search-not-phrase`, `search-prefix`, `search-private-store`, `shop-ship-twice`, `shop-half-hold`, `shop-test-tiers`, `web-wrong-405`, `web-rest-of-path`, `web-test-bucket`.
- **10 exercises** (Set 1), five per language, drawn with Python's `random.Random(8)`: `python/bowling`, `python/dominoes`, `python/dot-dsl`, `python/list-ops`, `python/phone-number`, `javascript/binary`, `javascript/complex-numbers`, `javascript/go-counting`, `javascript/parallel-letter-frequency`, `javascript/two-bucket`. An exercise name counts once across languages and pilot names are excluded. A first draw without that rule returned `food-chain`, `bowling` and `list-ops` twice across languages and was replaced before any model saw it.
- The four exercises Glimmer missed are not rerun as a scored condition: that score could only go up.

## Conditions

| | Model | Thinking | Exercises | Runs per task |
|---|---|---|---|---:|
| A | Glimmer 1.5 30B IQ3_XXS | `low` | test file shown | 2 |
| B | Glimmer 1.5 30B IQ3_XXS | `medium` | test file shown | 2 |
| C | Qwen4-35B-A3B 3-bit | `low` | test file shown | 2 |
| A-hidden | as A | `low` | test file hidden, exercises only | 2 |
| C-hidden | as C | `low` | test file hidden, exercises only | 2 |

- **One change to the harness:** an option that adds the exercise's test file to the prompt. Without it the prompt stays exactly as in Phases 6 and 7, checked by a unit test. Exercises keep their one retry with the test output. Agent tasks do not change.
- Engines, sampling, context, the 10-minute limit and the 30-step limit are those of Phase 7 (DECISIONS D7.1).
- **Order:** A, B, C, then the hidden ones; the second round in reverse, so that a slow drift of the machine does not always hit the same model.
- **Machine:** browser and editor open, as on a normal day. Lowest free RAM is recorded per condition.

## Measures, fixed before the results

Headline, for every condition:

| Measure | Definition |
|---|---|
| Tasks solved | Of 26, average of the two runs; agent tasks and exercises also shown separately |
| Finished tasks per hour | Solved runs divided by the time of all runs, failures included |
| **Tokens per solved task** | Tokens written in all runs, failures included, divided by solved runs |
| **Failure cost** | Tokens and time spent on failed runs, per failed run and as a share of the total |

Also reported: tokens and time on the tasks that both compared conditions solved, solved on the first try against after the retry, malformed tool calls, and engine errors.

**Failure types,** one per failed run: hidden format, real bug, wrong approach, gave up early, out of time or steps, endless reply, malformed tool call, engine error. A failure counts as "hidden format" only if changing names, input parsing or output format alone makes the saved answer pass every test; those patches are kept with the results. Patched answers never change a score.

**Format guessing (question 3)** = exercises solved with tests shown minus exercises solved with tests hidden, same model and level.

Differences between conditions come with a 95% bootstrap interval that resamples tasks, not runs.

## Decision rule, fixed before the results

1. **Glimmer's level.** `medium` replaces `low` only if it solves at least 3 more of the 26 tasks (average of two runs). Otherwise `low` stays.
2. **Daily model.** Glimmer at that level against Qwen4 `low`: at least 3 more tasks solved wins. If they are closer than that, more finished tasks per hour wins. A model that leaves less than 6 GiB of RAM free with the browser and editor open cannot win.
3. **Second opinion.** The other model is recommended for the daily model's failures only if it solves at least a third of the tasks the daily model failed in both runs, and at least 2.
4. **A larger Glimmer file** (bartowski `IQ3_M`, 13.11 GB, estimated to fit at 64K) is proposed only if real bugs are more than half of the failures of Glimmer at the chosen level, with at least 4 such failures. It is a new download and needs its own approval.

If a gpt-oss model wins Phase 7 under its rule, this plan stops and comes back for approval with that model added.

## Time

From the pilot averages (Glimmer 42 s per agent task and 64 s per exercise, Qwen4 27 s and 144 s), and assuming that `medium` takes 2.5 times as long as `low`:

| | One round | Two rounds |
|---|---:|---:|
| A, B and C | about 1 h 50 min | about 3 h 40 min |
| Hidden conditions | about 35 min | about 1 h 10 min |

The hidden conditions add about a third, so they are included. If A, B and C take more than 6 hours, the hidden ones are cut to one run each and that is listed as a limitation.

## What this cannot show

- 26 tasks detect a large difference, not a small one. The margin of 3 tasks is a practical threshold, not a significance test.
- The exercises are public and the models may have seen them, tests included. This affects the hidden conditions most, so format guessing may be underestimated.
- The agent tasks and the failure labels come from this project's own author and agent. In Phase 6 a harness check ran 3 agent tasks on Qwen4 whose names were not recorded, so up to 3 of the 16 may not be new to that setup. Nothing was tuned on them.
- Glimmer runs on llama.cpp and Qwen4 on Caldera, so whole setups are compared.
- Phase 2 found that quality breaks at 3 bits, but on a 4B model. That may not carry over to a 30B model.

## Stages

| Stage | What happens | Stops for approval |
|---|---|---|
| 8.0 | This plan | **yes** |
| 8.1 | Test-file option, unit tests, before-and-after check of the 26 tasks | no |
| 8.2 | One smoke run per condition on tasks outside the 26 | only if the engine fails |
| 8.3 | Scored runs | no |
| 8.4 | Failure labels, results, DECISIONS entry | **yes**, before any push |
