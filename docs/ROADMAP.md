# Roadmap

## Stage 1: this branch (done)
- [x] Public dataset (IMaTS-McGill) cleaned, split into trips, leakage-checked features (base, extended, long-context)
- [x] Five base regressors tuned with RandomizedSearchCV and GroupKFold (boosters), fixed settings for RF and ET
- [x] Voting, Stacking, Extension Voting, Extension Stacking (group-aware meta-learner folds)
- [x] Trip-wise and vehicle-wise evaluation, T+0 and T+5, repeated-split check
- [x] SHAP (exact for the stack) and LIME, with plain-language feature names
- [x] 5-second-average forecast chosen by grouped cross-validation, scored once, with bootstrap intervals ([FORECAST.md](FORECAST.md))
- [x] Pre-registered benchmark: 33 models, three split protocols, four tasks, new ensemble designs, why-ensembles analyses, SHAP stability ([paper/](paper/README.md))
- [x] Findings and generated tables ([paper/findings.md](paper/findings.md), [paper/tables.md](paper/tables.md))

## Paper (next)
- [ ] Second dataset check (VED): needs its own dated pre-registration entry before any fitting
- [ ] Stride sensitivity, tuned-versus-fixed models, learning curve over the number of training vehicles
- [ ] More repeats of the unseen-trip and unseen-vehicle splits
- [ ] Explanations on the forecast task and for the stack and the neural net
- [ ] Write the paper from `paper/findings.md` and `paper/outline.md`; refresh the Stage I report document

## Stage 2: the application (specified, built to M10, kept off this branch)
Accounts, vehicle logs, upload and validation, a dashboard, findings, and a grounded chatbot. Modules M1 to M10 were built and evaluated; the code is on the branch
`archive/stage2-full`. Specifications and open items per module: [stage2/README.md](stage2/README.md). Deployment files (M11) exist and are described in [DEPLOY.md](DEPLOY.md); the image has not been built and nothing is deployed.
