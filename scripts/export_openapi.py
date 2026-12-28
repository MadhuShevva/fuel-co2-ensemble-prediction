"""Write backend/openapi.json from the app. The frontend client is generated from this file; a test fails when it is stale."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "backend")]

from fuelco2_api.app import create_app  # noqa: E402
from fuelco2_api.settings import Settings  # noqa: E402

app = create_app(Settings(auth_mode="dev"))
out = ROOT / "backend" / "openapi.json"
out.write_text(json.dumps(app.openapi(), indent=1, sort_keys=True) + "\n")
print("wrote", out)
