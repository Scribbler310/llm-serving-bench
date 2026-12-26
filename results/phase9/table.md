# Phase 9 results: pictures

Run 2026-12-26. Plan and rules, written first: [docs/PLAN-phase9.md](../../docs/PLAN-phase9.md). Scores from `python -m agentbench.phase9_report` ([summary.json](summary.json)); every website finding with its verdict: [judged.json](judged.json).

## Scores

The projector ran on the CPU in all of these. The card held 13.1 GiB in total, desktop included.

| Test | Task | Score | Seconds per picture | Lowest free RAM | Verdict |
|---|---|---|---:|---:|---|
| A1 | Problems on the live website, 24 answers | 14 findings: 3 real, 6 by design, 5 invented | 38 | 5.8 GiB | **with verification** |
| A2 | The same views with one planted problem | 19 of 24 found (phone 12 of 12, desktop 7 of 12) | 38 | 5.8 GiB | |
| B | Floor plan | skipped, no plans available | | | |
| C | One page to structured data, 3 runs | 162 of 162 fields and numbers, nothing invented | 64 | 5.7 GiB | **daily** |
| C, 1,024 tokens | The same at the default picture size | 151 of 162, with 2 wrong numbers and 2 wrong job titles | 56 | 6.2 GiB | with verification |
| D | Flood or no flood, 20 pictures, 2 runs | floods 4 of 10 in both runs, false alarms 0 of 10 | 16 | 6.2 GiB | **not usable** |

Free RAM was measured with Chrome and VS Code open. The floor set in the plan is 6 GiB, so this setup misses it slightly.

## A. Website

- **What it is good at:** obvious problems. It found every planted one on the phone views, and named the right element each time.
- **What it misses:** small shifts on a wide screen. A 24 px indent and a 44 px extra gap on the 1440 px views were missed in both runs; the same kinds of problem were found on the phone views, where they take up more of the picture. A text placed over a heading was found in one of two desktop runs.
- **What it invents:** mostly contrast. Four of the five invented findings call text too faint that has a contrast of 7.1 or 7.9 to 1 (4.5 is the usual minimum). The fifth reports uneven gaps where all three are 16 px.
- **It stays quiet on clean pages:** 19 of 24 answers on the live site were an empty list.
- **Three findings were real,** two of them the same one: on a phone, "Message me on LinkedIn" takes two lines, and the Hugging Face address is cut short.

| Example | Verdict |
|---|---|
| "The GitHub card runs past the right edge of its dark container, with its external-link arrow extending beyond the container." | planted problem, found |
| "The URL text is truncated with an ellipsis and runs past the available width inside its container." | real |
| "The Quantization tile runs past the right edge of the screen and its label is cut off." | by design: a moving row that fades out |
| "The '17 skills' text under 'LLMs and agents' is too faint to read against the dark background." | invented: 7.9 to 1 |

## C. Document

All 35 fields and 19 numbers were right in all three runs, and the three fields that are not on the page stayed empty. One run also listed a correct number from a heading, although only bullet points were asked for.

At the model's default picture size the text gets too small, and it starts to guess. Errors in three runs: "half" became "20%", 4.97 became 4.7, and one job title was misread two ways. The answers looked just as confident. **Set `--image-max-tokens 2048` for documents.**

## D. Road camera

Same 20 pictures and question, labelled by hand in road-flood-watch:

| | Floods found, of 10 | False alarms, of 10 | Time per picture |
|---|---:|---:|---:|
| Glimmer, run 1 / run 2 | 4 / 4 | 0 / 0 | 16 s |
| gemma4:12b, one run | 4 | 1 | 2.7 s |
| Flood model of road-flood-watch | 10 | 0 | about 0.02 s |

- Glimmer finds a road that is completely under water by day (3 of 3, twice). At night, or when only part of the lane is under water, it found 2 of 14.
- **Its reasons sound right and are wrong.** On a flooded street at night: "The lanes are wet and shiny with headlight glare and rain droplets on the lens, but lane paint remains visible and there is no sharp-edged mirror puddle covering the driving area."
- Some "part" pictures are close calls even for a person. The question also says that standing water hides the lane paint, which clear shallow water does not. It was kept so that the comparison with gemma4 is fair.
- This draw flatters the flood model: on all 163 pictures it found 37 of 38 floods with 26 false alarms in 125.

## Memory and speed

At 32K context. Reading speed is for a prompt of 7,900 tokens, before and after the first picture.

| Setup | Card, total | Shared memory | Picture | Text read, before / after | Writing |
|---|---:|---:|---:|---:|---:|
| Text only | 12.8 GiB | 0.2 GiB | | 1,390 / | 40 tok/s |
| On the card, 1,024 tokens | 15.4 GiB | 0.4 GiB | 1 to 1.5 s | 1,380 / **510 to 580** | 39 tok/s |
| **On the card, 2,048 tokens** | 15.4 GiB | 0.8 GiB | 9 to 10 s | 1,360 / 1,380 | 40 tok/s |
| On the CPU, 2,048 tokens | 13.1 GiB | 0.2 GiB | 25 s | 1,380 / 1,390 | 40 tok/s |

"Picture" is the projector's time for one 1440 x 900 screenshot. The full page of Test C took 32 s on the CPU and 12 s on the card.

**The spill costs less than the plan assumed.** With the projector on the card, the page of Test C took 48 s instead of 64 s, the lowest free RAM was 6.4 GiB instead of 5.7, and the answers were as good (162 of 162). At 1,024 tokens the server reads text at well under half speed after the first picture; this happened both times it was tried, and the cause was not found.

## Limits

12 views, 1 page and 20 pictures from one camera. The findings were judged by this project's agent, with measurements but no second judge. The planted problems are clear ones. The page is a clean print; a photo or a scan was not tested. The card setup was tested on the document and the speed checks, not on Tests A and D.
