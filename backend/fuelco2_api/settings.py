"""Settings read from the environment once, so tests and deployments change behaviour without code edits."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    return v if v not in (None, "") else default


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(_env("FUELCO2_DATA_DIR", str(ROOT / "backend" / "data"))))
    serving_dir: Path = field(default_factory=lambda: Path(_env("FUELCO2_SERVING_DIR", str(ROOT / "Models" / "serving"))))
    sample_dir: Path = field(default_factory=lambda: Path(_env("FUELCO2_SAMPLE_DIR", str(ROOT / "backend" / "sample"))))
    environment: str = field(default_factory=lambda: _env("ENVIRONMENT", "development"))
    # auth: "jwks" (Supabase asymmetric keys), "secret" (Supabase HS256 secret), "dev" (development only: "Bearer dev:<user>") or
    # "local" (a personal install on one computer, no passwords: "Bearer local:<name>"; see docs/DEPLOY.md before using it anywhere but your own machine)
    auth_mode: str = field(default_factory=lambda: _env("AUTH_MODE", "jwks"))
    supabase_url: str | None = field(default_factory=lambda: _env("SUPABASE_URL"))
    jwt_secret: str | None = field(default_factory=lambda: _env("SUPABASE_JWT_SECRET"))
    jwt_audience: str = field(default_factory=lambda: _env("JWT_AUDIENCE", "authenticated"))
    cors_origins: list[str] = field(default_factory=lambda: [o for o in (_env("CORS_ORIGINS", "http://localhost:5173") or "").split(",") if o])
    # limits (the contract in docs/stage2/m06-backend-api.md)
    # storage: "local" (SQLite and a folder) or "postgres" (Supabase Postgres, with files in Supabase Storage or a folder)
    store: str = field(default_factory=lambda: _env("STORE", "local"))
    database_url: str | None = field(default_factory=lambda: _env("DATABASE_URL"))
    blobs: str = field(default_factory=lambda: _env("BLOBS", "supabase" if _env("STORE") == "postgres" else "local"))
    supabase_service_key: str | None = field(default_factory=lambda: _env("SUPABASE_SERVICE_KEY"))   # server side only; never in the frontend
    max_upload_bytes: int = 25 * 1024 * 1024
    job_timeout_s: float = 120.0
    sync_jobs: bool = False                  # tests run the pipeline inline
    upload_rate_per_hour: int = field(default_factory=lambda: int(_env("UPLOAD_RATE_PER_HOUR", "30")))
    chat_rate_per_hour: int = field(default_factory=lambda: int(_env("CHAT_RATE_PER_HOUR", "120")))
    sample_chat_rate_per_hour: int = field(default_factory=lambda: int(_env("SAMPLE_CHAT_RATE_PER_HOUR", "20")))
    max_vehicles_per_user: int = 20
    max_reports_per_vehicle: int = 200
    with_lime: bool = True
    # the built frontend (frontend/dist). When it exists the API also serves the web app, so one container is the whole product.
    web_dist: Path | None = field(default_factory=lambda: Path(_env("FUELCO2_WEB_DIST")) if _env("FUELCO2_WEB_DIST") else None)

    allow_local_auth: bool = field(default_factory=lambda: _env("ALLOW_LOCAL_AUTH") == "1")

    def __post_init__(self):
        if self.auth_mode == "dev" and self.environment == "production":
            raise RuntimeError("AUTH_MODE=dev is refused when ENVIRONMENT=production")
        if self.auth_mode == "local" and self.environment == "production" and not self.allow_local_auth:
            raise RuntimeError("AUTH_MODE=local has no passwords: anyone who can reach the page can use any name. It is refused when ENVIRONMENT=production "
                               "unless ALLOW_LOCAL_AUTH=1 is set, which the docker-compose.yml of a personal install does. Do not set it on a public host.")
