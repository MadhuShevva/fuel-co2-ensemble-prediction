# The project in one document

**Ensemble Learning Framework for Vehicle Fuel Consumption and CO₂ Emission Prediction Using Automotive Performance Data**
B.Tech final-year project, CSE (Data Science), CVR College of Engineering, Hyderabad. Team: Shevva Madhusudhan Reddy, Kallu Abhinav Reddy,
Modhumpelly Jayavardhan. Guide: Dr. N. Satyanarayana.

## 1. The question

A car's engine computer reports dozens of signals every second: speed, engine speed, air flow, manifold pressure, throttle, temperatures.
Fuel burn and CO₂ come out of the tailpipe, and measuring them directly needs expensive equipment. Can we **estimate** the fuel and CO₂ rate
of the current second from the signals a normal car already reports, and can we **forecast** what they will be a few seconds later?

Why it matters: drivers and fleets can see what an action costs, and engineers can study emissions without a gas analyser in every car.

The second question is the research one: published work on this topic often reports R² above 0.99 with ensemble models. **Do ensembles really
win, or do those scores come from how the data was split?**

## 2. The data

The public IMaTS-McGill on-road dataset: 1-Hz recordings from 34 on-road experiments with 27 vehicles in three classes (Class I ICEV, Class I HEV, Class II).
After cleaning (fixing timestamps, removing impossible values, filling gaps of up to 3 s, cutting each file into trips), the Stage 1 tables use
74 trips. The paper benchmark uses the 25 vehicles and 71 trips that have every required signal. The data is not stored in this repository;
`scripts/get_public_dataset.sh` downloads it. See [`Dataset/README.md`](../Dataset/README.md).

## 3. The method, step by step

1. **Trips.** A gap of more than 60 seconds starts a new trip; trips shorter than 30 s are dropped.
2. **Features.** Everything is built from the current and the past seconds of the same trip: speed and acceleration, lags, rolling averages,
   air-flow physics, time and distance since the last stop. About 100 to 150 features. A unit test changes the future and checks that no
   earlier feature moves. The CO₂ model never sees a fuel signal.
3. **Targets.** Three: the current second (T+0), one second 5 s ahead (T+5), and the **mean of the next 5 seconds** (W5). W5 is the sensible
   forecast target because the exact value 5 s ahead depends on what the driver decides to do, which no past signal contains.
4. **Splits that do not leak.** Neighbouring seconds are almost identical, so a random split puts near-copies of test rows in training.
   We hold out whole **trips** or whole **vehicles**. The random split is still run, on purpose, as the "leaky" protocol (P1) so we can measure how much it inflates scores.
5. **Models.** Five tree models (Random Forest, Extra Trees, XGBoost, LightGBM, CatBoost), ensembles built from them (Voting, Stacking, Extension Stacking with a Ridge
   meta-model trained on out-of-fold predictions), and non-ensemble references (linear, kNN, SVR, decision tree, small neural net). 33 models in all.
6. **New designs.** N1 a stack gated by driving regime, N2 a stack anchored on a physics model, N3 a switch between "stays as now" and the model.
7. **Explanations.** SHAP (exact, also for stacks) and LIME, with plain-language feature names grouped by cause (air flow and engine load, speed, history, vehicle type, ...).

## 4. What we found

All numbers: [paper/findings.md](paper/findings.md) and [paper/tables.md](paper/tables.md). Mean R² over four tasks on **unseen vehicles** unless stated.

* **Estimating the current second works.** R² about 0.90 to 0.96 on unseen trips and vehicles. Forecasting one second 5 s ahead is hard (0.35 to 0.44), for every model.
  Forecasting the 5-second average does better (0.59 to 0.65 on its own target), mostly because the target changed, not because the model did.
* **A random split overstates every model, and not equally.** Every one of 30 models scores random rows > unseen trips > unseen vehicles. Flexible models lose about 0.09 R² when
  the split stops leaking; linear models lose about 0.02. The ranking of models changes too (Kendall τ 0.54 between random and unseen-vehicle rankings).
* **Ensembles do not clearly beat the best single model on unseen vehicles.** The best ensemble (0.786–0.789) is ahead of the best single tree model (0.781) by less than its uncertainty,
  and a plain Ridge model on physics features reaches 0.777. Ensembles do clearly beat non-ensemble models when the split leaks.
* **Why.** The five tree models make almost the same mistakes (error correlation 0.93 to 0.97 on the forecast tasks). What they miss is second-to-second variation that nobody predicts, not a
  vehicle-specific offset (4 to 14 % of the error).
* **The new designs did not help** (N1, N2 about zero; N3 clearly worse). They are reported as negative results.
* **Explanations.** The features SHAP ranks highest are stable across resamples of the training vehicles for averaging ensembles (Random Forest, Voting: top-8 overlap 0.92) and less stable for
  boosting (CatBoost 0.77). LIME agrees with SHAP on direction but fits weakly (median local R² 0.16). Air-flow and engine-load features carry about two thirds of the importance.

## 5. What it means (and what it does not)

The honest claim is a **leakage-controlled benchmark**: how much evaluation protocol changes the answer, and that on this dataset ensembles are at best equal to the strongest single model
once whole vehicles are held out. It is not a claim that ensembles "work best". Limits: 25 vehicles, one region, conventional and hybrid cars, fuel estimated from sensors not measured,
one repeat of the unseen-vehicle split. A second dataset would remove the largest doubt and is the main open item.

## 6. How the work is organised

| Part | Where |
|---|---|
| The code | `src/fuelco2/` ([STAGE1_GUIDE.md](STAGE1_GUIDE.md)) |
| The first-round comparison and the forecast search | `docs/RESULTS.md`, `docs/FORECAST.md`, `results/` |
| The research paper workspace: pre-registration, findings, tables, outline | `docs/paper/` |
| Step-by-step record of every change and why | `docs/DEVLOG.md` |
| The planned application (accounts, upload, dashboard, grounded chatbot) | `docs/stage2/` (code on branch `archive/stage2-full`) |

Working rules used throughout: decisions are written down before an experiment is run; test splits are scored once; every number in a document comes from a result file made by a script;
negative results stay in.

## 7. Stage 2 in two paragraphs

Stage 2 turns the models into an app: a person signs in, adds a vehicle, uploads a log, and sees the estimated fuel and CO₂ rate second by second, a labelled 5-second forecast next to the plain
"stays as now" baseline, plain-language reasons from SHAP and LIME, a short list of findings (idling, hard braking, cold start), and a chat that answers questions about that trip only,
with every number checked against the computed report. It was built module by module (M1 to M10) with an evaluation for each; the specifications are in [stage2/](stage2/README.md).

It is not on this branch because the research paper needs Stage 1 to be clean and complete first. Deployment (M11) was deferred until after the paper. The full code stays recoverable on the branch `archive/stage2-full`.
