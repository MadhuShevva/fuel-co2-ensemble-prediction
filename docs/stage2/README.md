# Stage II: from models to a useful app

Stage I produced a leakage-checked pipeline, honest results and the first versions of the explanation, report and chat code.
Stage II turns it into an app that a driver or fleet owner can use, and builds the evidence (per-module evaluations) that the
app is trustworthy. This folder specifies it **module by module**. Every module file has the same sections: purpose, status,
scope, contract, data, evaluation, acceptance tests, tasks, risks, dependencies.

## What the app does

1. A person signs in, adds one or more **vehicles** and uploads **OBD/PEMS logs** for them.
2. The app validates the log, cuts it into trips and, per trip, shows:
   * the **estimated fuel and CO₂ rate** second by second (the current-second estimate, R² about 0.9 on held-out data),
   * the **forecast of the average rate over the next 5 seconds** (R² about 0.6 to 0.65), always shown next to the plain
     "stays as now" baseline so users can see when the model adds nothing,
   * **why**: SHAP and LIME explanations in plain language, grouped by cause (acceleration, engine load, idling, cold start, ...),
   * a short list of **findings** with severity and a general tip (idling, hard braking, cold start, high speed, data problems),
   * a **chat** that answers questions about that trip only, from the computed facts, with every number checked.
3. Reports are stored per user and vehicle so trips can be compared over time.

What it deliberately does **not** do: diagnose faults, give legal or financial advice, answer general questions, or claim
the 5-second forecast is accurate.

## Architecture

```mermaid
flowchart LR
  B["Browser<br/>React dashboard"] -->|JWT| API["FastAPI backend"]
  B -->|sign in| SB[("Supabase<br/>Auth + Postgres + Storage")]
  API -->|verify JWT, RLS-scoped queries| SB
  API --> V["Validate and map columns"]
  V --> A["fuelco2: trips, features"]
  A --> M["Serving models<br/>estimate + 5 s forecast"]
  M --> X["SHAP / LIME"]
  X --> D["Diagnose: findings, events"]
  D --> R[("reports.facts JSON")]
  R --> C["Chat service"]
  C --> G["LLM adapter<br/>free hosted model"]
  C --> K["Guards: scope gate,<br/>number check, rule fallback"]
```

Decisions already taken (from the earlier planning round):

| Topic | Decision |
|---|---|
| Frontend / backend | React (Vite, TypeScript) and FastAPI, one Docker image serving both |
| Accounts and storage | Supabase: Auth, Postgres with row-level security, Storage for uploaded logs |
| Chat model | A free hosted model behind the existing OpenAI-compatible adapter (Groq, Gemini or OpenRouter presets exist in `chat.py`); a rule-based answerer when no key is set or the model fails |
| Column mapping | Separate module, built last, so Stage II does not depend on it |
| Build order | Backend and grounded chatbot first, then frontend, then mapping |
| Evaluation | Every module has its own evaluation and a `make eval` target that writes `evals/REPORT.md` |

One `fuelco2` package is used for training and serving, so the app can never build different features than the model saw.

## Modules and build order

| # | Module | Spec | State in the repo |
|---|---|---|---|
| M1 | Model serving: estimate and 5-second forecast | [m01-model-serving.md](m01-model-serving.md) | models and `Predictor` exist; compact bundles and the baseline gate to do |
| M2 | Analysis service: trips, rates, mileage, events | [m02-analysis-service.md](m02-analysis-service.md) | partly in `diagnose.py` |
| M3 | Explanations: SHAP and LIME | [m03-explanations.md](m03-explanations.md) | `explain.py` done, tested for additivity |
| M4 | Diagnosis: findings and tips | [m04-diagnosis.md](m04-diagnosis.md) | `diagnose.py` done, synthetic-trip tests to extend |
| M5 | Grounded chatbot | [m05-grounded-chatbot.md](m05-grounded-chatbot.md) | built and evaluated (rules and scripted models); hosted run and human scoring open |
| M6 | Backend API and report store | [m06-backend-api.md](m06-backend-api.md) | built and evaluated with a local store; Supabase store, TypeScript client and expiry job open |
| M7 | Accounts and vehicles (Supabase) | [m07-auth-and-vehicles.md](m07-auth-and-vehicles.md) | built and evaluated on PostgreSQL with a Supabase stand-in; real-project run, auth screens and social login open |
| M8 | Upload and validation | [m08-upload-and-validation.md](m08-upload-and-validation.md) | built and evaluated on real held-out trips; five-reader message check and scope warning open |
| M9 | Frontend | [m09-frontend.md](m09-frontend.md) | not started |
| M10 | Column mapping (later) | [m10-column-mapping.md](m10-column-mapping.md) | not started |
| M11 | Deployment, CI and operations | [m11-deploy-ci-ops.md](m11-deploy-ci-ops.md) | tests run in CI |
| X | Privacy and security (cross-cutting) | [privacy-and-security.md](privacy-and-security.md) | to specify per module |
| X | Evaluation framework | [evals.md](evals.md) | |
| R | Research track for the paper | [research-track.md](research-track.md) | after Stage II |

Recommended order: **M1, M2, M5 (with M3 and M4 already there), M6**, then **M7, M8, M9**, then **M11**, then **M10**. The backend
and chatbot are demonstrable from the command line and from the API docs page before any screen exists.

## Rules that every module follows

1. **No number without a source.** Anything shown to a user or sent to the chat model comes from a computed field; nothing is typed by hand.
2. **Honest framing.** Estimates are called estimates, the forecast is labelled as less accurate, explanations are labelled "what the model relies on".
3. **Grouped evaluation only.** Unseen trips and unseen vehicles; never random rows.
4. **One contract.** The JSON shapes in [m06-backend-api.md](m06-backend-api.md) are the single source of truth; the frontend types are generated from the OpenAPI file.
5. **Fail soft.** A missing LLM, a failed LIME run or a dropped sensor degrades the answer (rules, no second opinion, a data warning); it never crashes a report.
6. **Tests first for guards.** Scope gate, number check, upload validation and row-level security each have tests that fail when the guard is removed.

## Definition of done for Stage II

* Every module's acceptance tests pass in CI, and `make eval` regenerates `evals/REPORT.md` with every gate met or an explained exception.
* A new user can sign in, add a vehicle, upload the sample log and read a report and a grounded answer in under five minutes, on the deployed app.
* The README states the measured accuracy, the forecast's limits and the dataset citation.
* A reviewer can reproduce the headline numbers from the repository with the documented commands.
