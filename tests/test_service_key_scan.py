import base64
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_no_service_key as scan      # noqa: E402


def fake_jwt(role: str) -> str:
    b = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()    # noqa: E731
    return f"{b({'alg': 'HS256', 'typ': 'JWT'})}.{b({'role': role, 'iss': 'supabase'})}.{'x' * 20}"


def test_a_service_role_key_in_a_bundle_is_found(tmp_path):
    (tmp_path / "app.js").write_text(f'const k="{fake_jwt("service_role")}";')
    assert scan.scan(tmp_path) and "service_role" in scan.scan(tmp_path)[0]


def test_the_public_anon_key_is_allowed(tmp_path):
    (tmp_path / "app.js").write_text(f'const k="{fake_jwt("anon")}";')
    assert scan.scan(tmp_path) == []


def test_server_variable_names_in_a_bundle_are_found(tmp_path):
    (tmp_path / "x.js").write_text("process.env.SUPABASE_SERVICE_KEY")
    assert scan.scan(tmp_path)


def test_a_clean_bundle_passes(tmp_path):
    (tmp_path / "x.js").write_text("console.log('hello')")
    assert scan.scan(tmp_path) == []
