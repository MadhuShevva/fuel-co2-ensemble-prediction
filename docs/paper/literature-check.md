# Novelty check: fuel and CO₂ estimation and forecasting from OBD data

## What is already published

The data group behind your dataset has already published stacking ensembles for fuel and CO₂ rates. [Moradi and Miranda-Moreno 2022](https://doi.org/10.3390/su14031900) use 35 cars (Montreal, Bucaramanga, Tehran), second-by-second OBD, recurrent networks per vehicle, stacking with eight meta-regressors, and category-level "supermodels" validated leave-one-vehicle-out. They report R² of 0.95 for fuel rate and 0.88 for CO₂ on the supermodels. In the text I read, they predict the instantaneous value (from current and past seconds) and make 5 and 10 second values by averaging 1-second predictions; I saw no multi-second-ahead forecast and no SHAP or LIME. It is not stated whether their RNN-stage split holds out rows, trips or vehicles.

Generic machine-learning comparisons for vehicle CO₂ are common: [Gurcan 2024](https://doi.org/10.7717/peerj-cs.2234) (not read in full) compares 18 regressors and finds ensembles best, and [Ibrahim and Zakzouk 2026](https://doi.org/10.1371/journal.pone.0342418) (not read in full) build a framework for fuel and CO₂ in hybrid and combustion vehicles.

Explainability on fuel models exists: [Barbado and Corcho 2022](https://doi.org/10.1016/j.engappai.2022.105222) (not read in full) combine anomaly detection with interpretable models and SHAP/LIME relevance on fleet telematics.

The closest match to the Stage 2 chatbot is [Karlsson et al. 2026](https://doi.org/10.1016/j.trip.2026.102270): LightGBM predicts fuel efficiency from weekly to monthly truck telemetry, SHAP picks the strongest positive and negative behaviour, and a retrieval-augmented LLM turns it into coaching. The paper describes no check of the LLM's output against the SHAP values or numbers, no per-second OBD data and no forecasting. Its experts found retrieval grounding did not consistently improve feedback.

## What I did not find (searches are not exhaustive)

* A per-second 5-second-ahead fuel or CO₂ forecast from OBD, evaluated on unseen vehicles against a "stays as now" baseline.
* A measured test of numeric faithfulness (a guard on the numbers an LLM states) for explanations of per-trip vehicle telemetry.
* A leakage-controlled comparison (random rows vs unseen trips vs unseen vehicles) for OBD fuel and CO₂ models.

## Another dataset for external validity

[Oh et al. 2022](https://doi.org/10.1109/tits.2020.3035596) (not read in full): the Vehicle Energy Dataset has 383 cars in Ann Arbor with OBD loggers, including 264 gasoline cars, 92 hybrids and 27 plug-in or electric vehicles.
