#!/usr/bin/env bash
# One-shot setup for macOS: system tools, Python venv, every Stage I + Stage II dependency, data, tests.
# Usage (from the repo root):  bash scripts/setup_mac.sh
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== 1/6 system tools (Homebrew)"
if ! command -v brew >/dev/null; then
  echo "Homebrew is missing. Install it from https://brew.sh, open a new terminal, then re-run this script."; exit 1
fi
brew install git libomp node || true          # libomp: required by XGBoost/LightGBM on macOS; node: Stage II dashboard
# Optional, heavy (Stage II deployment): brew install --cask docker

echo "== 2/6 Python virtual environment"
PY=$(command -v python3.12 || command -v python3.11 || command -v python3.13 || command -v python3)
echo "using $($PY --version) at $PY"
$PY -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip wheel setuptools

echo "== 3/6 Python packages (Stage I + notebooks + Stage II)"
pip install -e ".[explain,dev,notebooks,stage2]"
python -m ipykernel install --user --name fuelco2 --display-name "Python (fuelco2)"

echo "== 4/6 dataset"
bash scripts/get_public_dataset.sh

echo "== 5/6 sanity check of imports"
python - <<'PY'
import xgboost, lightgbm, catboost, sklearn, shap, lime, fastapi, uvicorn, anthropic, openai
print("all imports OK")
PY

echo "== 6/6 tests"
pytest -q

echo
echo "Done. Next time: source .venv/bin/activate"
