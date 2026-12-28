# Paper workspace

Working folder for the research paper that runs in parallel with the (paused) Stage II application. The directions come from [`../stage2/research-track.md`](../stage2/research-track.md). Rules: decisions are written before the experiments (see `preregistration.md`), test splits are scored once, every table in the paper is produced by a script and a committed result file, and failures are reported.

| File | Content | State |
|---|---|---|
| `preregistration.md` | Hypotheses, data, metrics and decision rules for each direction, dated before the experiment is run | direction 3 and 2 written; 1 waits for the second dataset |
| `stage1-benchmark-prereg.md` | Pre-registration of the Stage I benchmark: model families, three split protocols, new ensemble designs, why-ensembles analyses, explanation stability; dated 27 Dec 2026 before any run | run 27-28 Dec 2026; results in findings.md |
| `outline.md` | Paper structure, with the claim each section must support and the evidence file it will cite | draft |
| `literature-check.md` | The novelty and literature check (December 2026) that the directions come from | done once; sources to be re-read before writing |
| `evidence.md` | What we already have, what is still missing, and where each number comes from | updated per module |

## Current position (honest)

* The Stage I result alone is not novel: ensembles for fuel and CO₂ prediction exist. What is new is the protocol (vehicle and trip splits with intervals) and what it shows about forecasting.
* Evidence so far for direction 2 comes from one hybrid vehicle in the test set. It is a lead, not a result.
* Direction 3 (do generated explanations keep their numbers?) needs the chatbot module (M5) and a question set, so it follows M5.
* A second public dataset is required for directions 1 and 2. Candidate chosen and described in `evidence.md` (VED, 27 Dec 2026); it has no CO₂ column and fewer signals than Stage I, so the CO₂ comparison and the model inputs need a decision before any fitting.
| `findings.md`, `tables.md` | what the Stage I benchmark found; all tables generated from `results/paper/*.csv` by `scripts/paper_tables.py` |
