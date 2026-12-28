.PHONY: help install data test stage1 notebooks paper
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
