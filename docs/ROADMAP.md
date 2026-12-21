# Roadmap — Stage 2

Stage 1 (modelling and explainability) is complete. Stage 2 turns the trained models into a usable application.

- [ ] **Model serving** — export the final Extension Stacking models (trip- and vehicle-wise) with a stable preprocessing + feature-engineering function shared by the notebooks and the API.
- [ ] **FastAPI backend** — `/predict` (fuel and CO₂), `/explain` (SHAP values for a request), `/health`; input validation with Pydantic.
- [ ] **Frontend dashboard** — enter vehicle and driving parameters, view predictions, charts and SHAP explanations.
- [ ] **LLM chatbot** — answer questions about predictions and explanations in plain language, grounded in the model outputs.
- [ ] **Integration and deployment** — containerise (Docker), deploy, add tests and CI.
- [ ] **Report and demo** — final report (April 2027), architecture diagram, screenshots / demo link in the README.

Update this file, and the status table in the README, as items are completed.
