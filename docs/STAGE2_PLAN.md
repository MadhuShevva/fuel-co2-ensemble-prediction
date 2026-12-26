# Stage 2: From Models to a Public App

> Draft plan for the second half of the project. Items marked **[decide]** are choices we still have to make; the recommended option is listed first.

**Goal:** a public web app where anyone uploads a vehicle's telemetry file and gets (1) the estimated fuel and CO₂ output second by second, (2) a plain-language list of *what is wrong* with the trip, backed by SHAP and LIME, and (3) a chatbot that answers questions about that trip using only the computed results.

---

## 1. Where we are

| Area | Status |
|---|---|
| Stage 1 notebooks (cleaning, features, 7 models, SHAP/LIME) | Done, in repo |
| Shared `fuelco2` package (data, features, splits, models, train CLI, predictor) | Done, 17 tests passing |
| Baselines on the public IMaTS-McGill dataset | Done (see §2) |
| Explanation layer, diagnosis findings, grounded chat module | Written, **not yet tested end to end** |
| API, dashboard, deployment | Not started |

## 2. What the models can honestly do

LightGBM on the public dataset, grouped splits (never random rows), no fuel history as input:

| Target | Estimate now (T+0) unseen trips / vehicles (R²) | Forecast 5 s ahead (R²) |
|---|---|---|
| CO₂ rate | 0.919 / 0.894 | 0.429 / 0.355 |
| Fuel rate | 0.916 / 0.886 | 0.286 / 0.346 |

So the app's main promise is **estimating the current second**. Forecasting is offered as a clearly labelled, less accurate extra. The Stage 1 figures (R² 0.977 / 0.966) come from a data folder we have not been able to trace to the public dataset; they are not used here until their source is confirmed. **[decide: dataset source]**

## 3. Architecture (decoupled full stack, kept light)

```mermaid
flowchart LR
  U[User browser] --> F[React dashboard]
  F -->|upload CSV| A[FastAPI backend]
  A --> V[Validate columns, units, 1 Hz]
  V --> P[fuelco2 Predictor<br/>LightGBM bundle]
  P --> X[Explain: SHAP contributions]
  X --> D[Diagnose: findings + peak events]
  D --> R[(Report store<br/>SQLite + files)]
  R --> F
  F -->|question| C[Chat service]
  R -->|facts JSON| C
  C --> G{LLM adapter}
  G -->|hosted API| H[Claude / other]
  G -->|local| O[Ollama]
  G -->|no key| B[Rule-based answers]
  C --> K[Grounding guard:<br/>every number must exist in facts]
  K --> F
```

**Why this shape:** one `fuelco2` package is used for training and for serving, so the app can never build different features than the model was trained on. The chatbot never sees raw data and never computes anything; it only phrases what the pipeline already calculated.

## 4. How "tell the user what is wrong" works

1. **Predict** every second of each trip.
2. **Explain** each prediction: SHAP gives each input's push up or down versus a typical prediction (LightGBM's built-in exact contributions). Inputs are grouped into causes: acceleration and braking, engine load, engine speed/gear choice, vehicle speed, idling, warm-up, road.
3. **Diagnose** with explicit, documented thresholds:
   - output vs typical for the same vehicle class in the training data
   - share of time idling and the emissions wasted there
   - hard-acceleration and hard-braking events
   - cold-start penalty, high-speed share
   - top peak events, each with its main drivers
   - if the file contains measured emissions: stretches where the measurement is well above what driving style explains, and how well the model agrees with the measurements
   - data warnings: not 1 Hz, empty sensors, impossible values, rows lost
4. **Second opinion:** LIME on the highest moment; the report states how many of LIME's top factors agree with SHAP.
5. **Report the model's own reliability** (held-out R²) next to every conclusion.

Findings are ranked high / medium / low / info, each with a one-line title, a detail sentence, its evidence and a vetted general tip.

## 5. Chatbot design

| Rule | How it is enforced |
|---|---|
| Answers come only from computed results | The LLM receives a facts JSON, not raw data; the system prompt forbids anything else |
| No invented numbers | A guard extracts every number in the reply and checks it against the facts; one retry, then a rule-based answer built straight from the findings |
| Works without any LLM | Rule-based client answers common questions (why the spike, what is wrong, how to reduce, can I trust it, is my data ok) |
| Click a point, ask about it | The dashboard sends that moment's SHAP/LIME explanation as extra context |
| Honest about limits | Prompt requires mentioning model accuracy and data warnings when relevant; no fault diagnosis claims |

LLM options are pluggable: hosted API (default), Ollama local, or none. **[decide]**

## 6. API (planned)

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/analyze` | Upload CSV + vehicle class + target; returns `report_id` and summary |
| GET | `/api/reports/{id}` | Full facts: findings, events, driver groups, reliability |
| GET | `/api/reports/{id}/series` | Time series for charts (predicted, measured if present) |
| GET | `/api/reports/{id}/moment?trip_id=&t=` | SHAP (+ optional LIME) for one second |
| POST | `/api/chat` | `{report_id, question, focus?}` → `{answer, source}` |
| GET | `/api/sample` | Built-in sample trip so visitors can try it without a file |
| GET | `/api/health` | Liveness and model version |

## 7. Dashboard (planned pages)

1. **Upload:** drag and drop, vehicle class picker, template CSV, validation errors in plain words.
2. **Overview:** headline, totals (g, g/km), findings list sorted by severity.
3. **Trip explorer:** time series with peak events highlighted; click a point to see its drivers and ask the chatbot about it.
4. **Why:** cause-group bar chart and global importance.
5. **Chat panel** on every page, with the source of each answer (AI or rules) shown.
6. **About/accuracy:** the honest results table and dataset citation.

## 8. Deployment

- Docker image for backend (with the built frontend served as static files) so there is **one container to deploy**.
- Serving model is a single LightGBM bundle (under 1 MB for CO₂ T+0), not the full ensemble, which is far too large for a free host.
- Free-tier host (Render, Hugging Face Spaces or similar; check current limits) **[decide]**.
- Secrets (LLM key) via environment variables, never in the repo.
- CI: tests on every push; optional auto-deploy on `main`.

Privacy: uploaded files are processed and kept only as long as the report; show a notice and delete after a set time. Trips contain GPS coordinates, so treat them as personal data.

## 9. Planned repository layout

```
src/fuelco2/          pipeline: data, features, splits, models, train, predict
                      explain.py   SHAP/LIME + plain-language names
                      diagnose.py  findings, peak events, data warnings
                      chat.py      grounded chat, LLM adapters, guard
backend/              FastAPI app (routes, schemas, report store)
frontend/             React dashboard
tests/                pipeline, explain, diagnose, chat guard, API
docker/ + Dockerfile
docs/                 architecture, API, viva notes
```

## 10. Decisions to make

| # | Decision | Options (recommended first) |
|---|---|---|
| 1 | Dataset source for the paper and resume | Confirm where `Dataset/Data` came from; if it is not the public data, use the public data as the primary dataset |
| 2 | Headline task | Estimate the current second; forecast as secondary / forecast as headline |
| 3 | Chatbot LLM | Hosted API behind an adapter + rule-based fallback / local Ollama only / rule-based only |
| 4 | User accounts | None at first (anonymous, delete after use) / login with SQLite users |
| 5 | Models in the app | One LightGBM per target / also let users pick a model |
| 6 | Frontend | React (plan B) / simple server-rendered pages if time is short |
| 7 | Hosting | Free cloud host with Docker / run locally and demo only |
| 8 | Team split | Pipeline + explain; backend + chat; frontend + deploy (names to assign) |

## 11. Milestones (report due April 2027)

| Weeks | Deliverable |
|---|---|
| 1 | Push v2 repo; confirm dataset; test explain/diagnose/chat on real trips |
| 2–3 | Full model comparison on public data; choose serving models; results tables by script |
| 4–5 | FastAPI backend + report store + tests |
| 6–8 | React dashboard (upload, overview, explorer, chat panel) |
| 9–10 | Docker, deployment, sample trip, privacy notice |
| 11–12 | Evaluation of the chatbot (grounding checks on a question set), polish, bug fixing |
| 13–14 | Report, paper update, demo script, viva practice |

## 12. Risks

| Risk | Mitigation |
|---|---|
| Users upload files in a different format | Strict validation with clear messages and a template file |
| Uploaded vehicle is unlike the training vehicles | Show class-seen flag and held-out accuracy; widen caveats |
| LLM says something unsupported | Grounding guard + rule-based fallback |
| Free host sleeps or has small memory | Small model, lazy loading, cached sample report |
| Explanations mistaken for diagnosis | Wording says "model estimate", never "fault"; tips are general |

## 13. Evaluation plan for Stage 2

- Models: grouped splits, report R², MAE, RMSE for T+0 and T+5, compared with a persistence baseline.
- Explanations: check SHAP additivity (base + contributions = prediction) and SHAP/LIME agreement.
- Findings: unit tests on synthetic trips with known idling, hard acceleration and data faults.
- Chatbot: a fixed question set; measure the share of answers that pass the guard without fallback and spot-check correctness by hand.

## 14. Viva cheat sheet

- **Why grouped splits?** Random rows leak neighbouring seconds of the same trip, which inflates scores.
- **Why is forecasting worse than estimating?** Driver actions in the next seconds are not predictable from the past; repeating the current value already scores low.
- **What does SHAP tell you?** How much each input moved this prediction versus a typical one; contributions add up exactly to the prediction.
- **Why LIME too?** An independent local check; where they agree we trust the explanation more.
- **How do you stop the chatbot hallucinating?** It only receives computed facts, and every number in its reply is verified against them.
- **Why LightGBM for serving?** Small, fast, accurate, and exact built-in SHAP.
