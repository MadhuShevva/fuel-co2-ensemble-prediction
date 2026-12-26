.PHONY: local web-install web-dev web-test web-build help install data test stage1 notebooks eval eval-m1 eval-m2 eval-m3 eval-m4 eval-m5 eval-m6 eval-m7 eval-m8 eval-m9 eval-m10 api check-sql check-key test-pg
help:      ## list the shortcuts
	@grep -E '^[a-z0-9]+:.*##' Makefile | sed 's/:.*##/\t/'
install:   ## install the package with every Stage I extra
	pip install -e ".[explain,dev,notebooks]"
data:      ## download the public dataset into Dataset/Data/
	bash scripts/get_public_dataset.sh
test:      ## run the unit tests
	python -m pytest -q
stage1:    ## reproduce every Stage I result (STRIDE=1 for full resolution, slow)
	bash scripts/run_stage1.sh
notebooks: ## rebuild and execute the two notebooks
	python scripts/build_notebooks.py
	python -m jupyter nbconvert --to notebook --execute --inplace Co2_Notebook.ipynb Fuel_Notebook.ipynb

eval-m1:   ## module 1 evaluation (needs the dataset; DATA=path)
	PYTHONPATH=src python evals/run_m1.py --data-dir $(or $(DATA),Dataset/Data)
eval-m2:   ## module 2 evaluation (needs the dataset; DATA=path)
	PYTHONPATH=src:evals python evals/run_m2.py --data-dir $(or $(DATA),Dataset/Data)
eval-m3:   ## module 3 evaluation (needs the dataset; DATA=path; about 10 min)
	PYTHONPATH=src:evals python evals/run_m3.py --data-dir $(or $(DATA),Dataset/Data)
eval-m4:   ## module 4 evaluation (needs the dataset; DATA=path)
	PYTHONPATH=src:evals python evals/run_m4.py --data-dir $(or $(DATA),Dataset/Data)
eval-m5:   ## module 5 evaluation: chat question set (needs the dataset; DATA=path; PROVIDER=groq|gemini|openrouter for the hosted run)
	PYTHONPATH=src:evals python evals/run_chat_eval.py --data-dir $(or $(DATA),Dataset/Data) $(if $(PROVIDER),--provider $(PROVIDER),)
eval-m6:   ## module 6 evaluation: API end to end, latency, load (needs the dataset; DATA=path; about 3 min)
	PYTHONPATH=src:backend:evals python evals/run_m6.py --data-dir $(or $(DATA),Dataset/Data)
eval-m7:   ## module 7 evaluation: row-level security, store parity, account deletion (needs PostgreSQL binaries; about 1 min)
	PYTHONPATH=src:backend python evals/run_m7.py
eval-m8:   ## module 8 evaluation: damaged-file corpus on real trips, repair fidelity, fuzzing, speed (needs the dataset; DATA=path; about 2 min)
	PYTHONPATH=src:backend:evals python evals/run_m8.py --data-dir $(or $(DATA),Dataset/Data)
eval-m9:   ## module 9 evaluation: browser tests, axe, 360 px, Lighthouse, key scan (needs node, Chrome, web-install and the model bundles; about 3 min)
	python evals/run_m9.py
eval-m10:  ## module 10 evaluation: column names, value fallback, units, swapped columns, Torque preset (needs the dataset; DATA=path; about 1 min)
	PYTHONPATH=src:backend:evals python evals/run_m10.py --data-dir $(or $(DATA),Dataset/Data)
web-install: ## install the frontend's packages (needs node 20+)
	cd frontend && npm install
web-dev:   ## run the web app on http://localhost:5173 (start `make api` in another terminal)
	cd frontend && npm run dev
web-test:  ## frontend: type-check, lint and component tests
	cd frontend && npm run typecheck && npm run lint && npm test
web-build: ## frontend production build, then fail if it contains a service-role key
	cd frontend && npm run build
	python scripts/check_no_service_key.py frontend/dist
check-key: ## fail if a frontend build contains the service-role key (usage: make check-key DIR=frontend/dist)
	python scripts/check_no_service_key.py $(DIR)
check-sql: ## fail if a migration leaves a table without row-level security
	python scripts/check_migrations.py
test-pg:   ## run the API tests against the Postgres store on a throwaway server
	FUELCO2_TEST_STORE=postgres python -m pytest tests/api tests/pg -q
local:     ## run API and web app together on http://localhost:5173 (development sign-in, data in .local-data/)
	bash scripts/run_local.sh
api:       ## run the API locally on http://localhost:8000 (AUTH_MODE=dev accepts 'Bearer dev:<user>'; development only)
	AUTH_MODE=dev PYTHONPATH=src:backend python -m uvicorn fuelco2_api.app:app_factory --factory --reload --port 8000
eval:      ## run all module evaluations and write evals/REPORT.md
	$(MAKE) eval-m1
	$(MAKE) eval-m2
	$(MAKE) eval-m3
	$(MAKE) eval-m4
	$(MAKE) eval-m5
	$(MAKE) eval-m6
	$(MAKE) eval-m7
	$(MAKE) eval-m8
	$(MAKE) eval-m9
	$(MAKE) eval-m10
	python evals/make_report.py
