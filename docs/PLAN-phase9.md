# Phase 9 plan: can the daily model read pictures?

Status: **done** 2026-12-26. Outcome: [DECISIONS D9.1](DECISIONS.md). Setup and downloads approved 2026-12-26. The rules below were written after the memory check and before any scored run.

Corrections after the runs: the page in Test C has 19 numbers in its bullet points, not 20 (a course code was counted by mistake). A comparison with the projector on the card was added after the scored runs and is reported apart from them.

## Why

Glimmer 1.5 30B IQ3_XXS is the daily coding model (DECISIONS D8.1). It also takes pictures if it gets its image projector. This phase adds that as a separate launch and tests it on three real jobs: checking a website, reading a document and judging a road camera. The text setup, its port and its llama.cpp build do not change.

## Setup

| | |
|---|---|
| Engine | llama.cpp b13718, ROCm 10.0, in `vendor/rocm-vision`. The build used so far, b13468, is about 8 hours older than Glimmer 1.5 picture support ([PR 35153](https://github.com/ggml-org/llama.cpp/pull/35153)) |
| Projector | `mmproj-Muse-Glimmer-1.5-30B-Q8_0.gguf` from unsloth, 1.91 GiB, marked `muse-glimmer-1.5`. The one from bartowski is marked as the 1.0 type and was not used |
| Context, port | 32K, 18092 |
| Picture size | up to 2,048 tokens. The model's own limit of 1,024 would shrink a 1440 x 900 screenshot |
| Projector runs on | the CPU. On the card it spilled about 0.6 GiB at this picture size (rule agreed before: if it spills, use the CPU) |
| Sampling | as in Phase 8: thinking `low`, temperature 1.0, top_p 0.95, top_k 64 |

## Tests

**A. Website check.** Six views of adithyabalaji.art at 1440 x 900 and 390 x 844, two runs each. The model looks for six kinds of problem: alignment, spacing, button labels that wrap, contrast, overlap and horizontal overflow. The prompt says that a page may have none.

- *A1, the live site.* It passed a full audit on 2026-12-25, so most reports should be false. Every finding is checked against the page's measured positions and colours and the picture:
  - **real:** it is there and it is a problem of that kind;
  - **by design:** described correctly, but deliberate (for example the cards that fade out at the edge of the wheel);
  - **invented:** what it describes is not there.
- *A2, planted problems.* The same 12 views with one problem each, one kind per view, added in the test browser only. The website itself was not changed. A problem counts as found if a finding names the right element and what is wrong with it, even under another of the six headings.

**B. Floor plan.** Skipped until the plans and their dimensions are available. No substitute was used.

**C. Document.** One private page, a resume, as a picture: 35 fields (contact, education, jobs, projects) and 20 numbers from the text, plus 3 fields that are not on the page and must stay empty. Three runs, and three more at the default 1,024 tokens. Only scores are published.

**D. Road camera.** 20 pictures from the locked camera of road-flood-watch, drawn with `random.Random(9)`: 10 with water in the way (5 covered, 5 part) and 10 clear (4 puddle, 3 wet, 3 dry), labelled by hand in that project. Same question and same drawn road outline as its gemma4 test, plus one sentence of reasoning. Two runs each. Compared with that project's flood model and gemma4 on the same 20 pictures. Pictures stay local.

## Verdicts, fixed before the results

| | Usable daily | Usable with verification | Not usable |
|---|---|---|---|
| A | at least 80% of findings on the live site real, and 80% of planted problems found | at least 50% of planted problems found, and at most 1 invented finding per picture | otherwise |
| C | at least 98% of fields and numbers right, nothing invented | at least 90% right | otherwise |
| D | at least 9 of 10 floods found and at most 2 of 10 false alarms, in both runs | at least 7 found and at most 3 false alarms, on average | otherwise |

Memory: at least 6 GiB of normal memory free with the browser and editor open.

## What this cannot show

- These are small samples: 12 views, 1 page and 20 pictures from one camera. They separate "works" from "does not", not good from very good.
- The findings are judged by this project's agent, with measurements but without a second judge.
- The planted problems are clear ones. Smaller ones would be missed more often.
- The road pictures were chosen half flooded, which is not how often roads flood.
