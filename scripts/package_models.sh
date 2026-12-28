#!/usr/bin/env bash
# Pack the serving models into one file for a GitHub release (they are not in git) and print its hash.
# The files are checked on download against Models/serving/manifest.json, which IS in git, so a swapped or damaged asset is caught.
set -euo pipefail
cd "$(dirname "$0")/.."
python scripts/fetch_models.py --check-local
tar czf fuelco2-serving-models.tar.gz -C Models serving
sha256sum fuelco2-serving-models.tar.gz
echo "Attach fuelco2-serving-models.tar.gz to a GitHub release, then set the repository variable MODELS_URL to its download address."
