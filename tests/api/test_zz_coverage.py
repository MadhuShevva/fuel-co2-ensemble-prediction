"""Runs last (file name sorts after the others): every endpoint of the contract has at least one success and one failure test."""
from fuelco2_api.app import API

from .helpers import COVERAGE, MODELS_PRESENT
import pytest

EXEMPT = {("GET", f"{API}/health"): {"fail"}}                  # liveness has no failure mode by contract
pytestmark = pytest.mark.skipif(not MODELS_PRESENT, reason="needs the serving bundles")


def test_every_endpoint_has_a_success_and_a_failure_test(client):
    assert COVERAGE, "this file must run after the other API tests (python -m pytest tests/api)"
    routes = {(m, r.path) for r in client.app.routes if r.path.startswith(API) and getattr(r, "methods", None) for m in r.methods - {"HEAD", "OPTIONS"}}
    missing = {}
    for key in sorted(routes):
        seen = COVERAGE.get(key, set()) | EXEMPT.get(key, set())
        if seen != {"ok", "fail"}:
            missing[key] = sorted({"ok", "fail"} - seen)
    assert not missing, f"endpoints without both a success and a failure test: {missing}"
