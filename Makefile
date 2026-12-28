.PHONY: local help install data test stage1 notebooks paper serving eval-m1 eval-m2 eval-m3 eval-m4 eval-m5 eval-m6 eval-m7 eval-m8 eval-m9 web-install web-dev web-test web-build eval-m10 lint contract smoke docker-build docker-up check-key check-sql test-pg api install-stage2
help:      ## list the shortcuts
	@grep -E '^[a-z0-9]+:.*##' Makefile | sed 's/:.*##/\t/'
install:   ## install the package with the explanation and test extras
	pip install -e ".[explain,dev,notebooks]"
data:      ## download the public dataset into Dataset/Data/
	bash scripts/get_public_dataset.sh
test:      ## run the unit tests
	python -m pytest -q
stage1:    ## reproduce every Stage I result (STRIDE=1 for full resolution, slow)
	bash scripts/run_stage1.sh
notebooks: ## rebuild and execute the two notebooks
	python scripts/build_notebooks.py
	python -m jupyter nbconvert --to notebook --execute --inplace notebooks/Co2_Notebook.ipynb notebooks/Fuel_Notebook.ipynb
paper:     ## regenerate the paper tables from the committed result files (no model fitting)
	PYTHONPATH=src python scripts/paper_tables.py

serving:   ## Stage II M1: train the four small serving bundles into Models/serving (needs the dataset; DATA=path; about 2 min)
	for t in co2 fuel; do \
	  PYTHONPATH=src python -m fuelco2.train --data-dir $(or $(DATA),Dataset/Data) --target $$t --horizon 0 --split vehicle --model lgbm --features extended --stride 2 --params results/tuned_params.json --target-history off --out-dir Models/serving; \
	  PYTHONPATH=src python -m fuelco2.train --data-dir $(or $(DATA),Dataset/Data) --target $$t --horizon 5 --target-kind window --split vehicle --model lgbm --features long --stride 2 --params results/tuned_params_forecast.json --target-history $$([ $$t = fuel ] && echo on || echo off) --out-dir Models/serving; \
	done
	PYTHONPATH=src python -c "from fuelco2.serving import write_manifest; write_manifest('Models/serving')"
eval-m1:   ## Stage II M1 evaluation: reproduction, latency, memory (needs the dataset and make serving; DATA=path)
	PYTHONPATH=src python evals/run_m1.py --data-dir $(or $(DATA),Dataset/Data)
eval-m2:   ## Stage II M2 evaluation: distance and trip totals on held-out vehicles (needs the dataset and make serving; DATA=path)
	PYTHONPATH=src:evals python evals/run_m2.py --data-dir $(or $(DATA),Dataset/Data)
eval-m3:   ## Stage II M3 evaluation: SHAP additivity, naming, SHAP vs LIME, stability, runtime (needs the dataset and make serving; DATA=path; about 10 min)
	PYTHONPATH=src:evals python evals/run_m3.py --data-dir $(or $(DATA),Dataset/Data)
eval-m4:   ## Stage II M4 evaluation: findings on held-out trips, evidence lint, stability (needs the dataset and make serving; DATA=path)
	PYTHONPATH=src:evals python evals/run_m4.py --data-dir $(or $(DATA),Dataset/Data)
eval-m5:   ## Stage II M5 evaluation: chat question set, rules floor and guard proof (needs the dataset and make serving; DATA=path; PROVIDER=groq|gemini|openrouter for the hosted run, key in your own environment)
	PYTHONPATH=src:evals python evals/run_chat_eval.py --data-dir $(or $(DATA),Dataset/Data) $(if $(PROVIDER),--provider $(PROVIDER),)
eval-m6:   ## Stage II M6 evaluation: API end to end, latency, load (needs the dataset and make serving; DATA=path; about 3 min)
	PYTHONPATH=src:backend:evals python evals/run_m6.py --data-dir $(or $(DATA),Dataset/Data)
eval-m7:   ## module 7 evaluation: row-level security, store parity, account deletion (needs PostgreSQL binaries; about 1 min)
	PYTHONPATH=src:backend python evals/run_m7.py
eval-m8:   ## module 8 evaluation: damaged-file corpus on real trips, repair fidelity, fuzzing, speed (needs the dataset; DATA=path; about 2 min)
	PYTHONPATH=src:backend:evals python evals/run_m8.py --data-dir $(or $(DATA),Dataset/Data)
eval-m9:   ## module 9 evaluation: browser tests, axe, 360 px, Lighthouse, key scan (needs node, Chrome, web-install and the model bundles; about 3 min)
	python evals/run_m9.py
web-install: ## install the frontend's packages (needs node 20+)
	cd frontend && npm install
web-dev:   ## run the web app on http://localhost:5173 (start `make api` in another terminal)
	cd frontend && npm run dev
web-test:  ## frontend: type-check, lint and component tests
	cd frontend && npm run typecheck && npm run lint && npm test
web-build: ## frontend production build, then fail if it contains a service-role key
	cd frontend && npm run build
	python scripts/check_no_service_key.py frontend/dist
eval-m10:  ## module 10 evaluation: column names, value fallback, units, swapped columns, Torque preset (needs the dataset; DATA=path; about 1 min)
	PYTHONPATH=src:backend:evals python evals/run_m10.py --data-dir $(or $(DATA),Dataset/Data)
lint:      ## ruff (syntax errors, undefined names, unused imports) and the frontend's type-check and lint; mypy is reported at the end
	ruff check src backend scripts evals tests
	cd frontend && npm run typecheck && npm run lint
	-mypy src backend | tail -1
contract:  ## regenerate backend/openapi.json and the TypeScript client; CI fails if they differ from what is committed
	PYTHONPATH=src:backend python scripts/export_openapi.py
	cd frontend && npx openapi-typescript ../backend/openapi.json -o src/api/schema.d.ts
smoke:     ## smoke-test a running deployment (usage: make smoke URL=http://localhost:8000 [SMOKE_TOKEN=... LOG=trip.csv])
	python scripts/smoke.py $(or $(URL),http://localhost:8000) $(if $(LOG),--log $(LOG),)
docker-build: ## build the personal-install image (sign-in is a name, no passwords; see docs/DEPLOY.md)
	python scripts/fetch_models.py --check-local
	docker build --build-arg VITE_AUTH_MODE=local -t fuelprint:local .
docker-up: ## build and run the personal install on http://localhost:8000
	docker compose up --build
local:     ## run API and web app together on http://localhost:5173 (development sign-in, data in .local-data/)
	bash scripts/run_local.sh
check-key: ## fail if a frontend build contains the service-role key (usage: make check-key DIR=frontend/dist)
	python scripts/check_no_service_key.py $(DIR)
check-sql: ## fail if a migration leaves a table without row-level security
	python scripts/check_migrations.py
test-pg:   ## run the API tests against the Postgres store on a throwaway server
	FUELCO2_TEST_STORE=postgres python -m pytest tests/api tests/pg -q
api:       ## run the API locally on http://localhost:8000 (AUTH_MODE=dev accepts 'Bearer dev:<user>'; development only)
	AUTH_MODE=dev PYTHONPATH=src:backend python -m uvicorn fuelco2_api.app:app_factory --factory --reload --port 8000
install-stage2: ## install the Stage II web-service packages (FastAPI, uvicorn, PyJWT, ...)
	pip install -e ".[stage2]"
