"""Pick the store named in the settings. Imports of the Postgres code happen only when it is asked for."""
from __future__ import annotations

from .settings import Settings
from .store import LocalStore, Store


def build_store(settings: Settings) -> Store:
    if settings.store == "local":
        return LocalStore(settings.data_dir)
    if settings.store != "postgres":
        raise RuntimeError(f"STORE must be 'local' or 'postgres', not {settings.store!r}")
    if not settings.database_url:
        raise RuntimeError("STORE=postgres needs DATABASE_URL")
    from .blobs import LocalBlobs, SupabaseBlobs
    from .pgstore import PostgresStore
    if settings.blobs == "supabase":
        if not (settings.supabase_url and settings.supabase_service_key):
            raise RuntimeError("BLOBS=supabase needs SUPABASE_URL and SUPABASE_SERVICE_KEY")
        blobs = SupabaseBlobs(settings.supabase_url, settings.supabase_service_key)
    else:
        blobs = LocalBlobs(settings.data_dir / "blobs")
    return PostgresStore(settings.database_url, blobs)
