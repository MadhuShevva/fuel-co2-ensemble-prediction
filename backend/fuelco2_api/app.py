"""The HTTP contract (docs/stage2/m06-backend-api.md). Routes validate and authorise; the library and the store do the work."""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
import uuid
from collections import OrderedDict, defaultdict, deque
from contextlib import asynccontextmanager

import numpy as np
import pandas as pd
from fastapi import Depends, FastAPI, File, Form, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from fuelco2 import __version__, chat, ingest
from fuelco2 import history as chat_history
from fuelco2 import config as C
from fuelco2 import mapping as colmap
from fuelco2.serving import ServingModels

from . import auth as auth_mod
from . import errors, pipeline
from .blobs import delete_auth_user
from .errors import ApiError, not_found
from .settings import Settings
from .store import Store
from .stores import build_store

API = "/api/v1"
log = logging.getLogger("fuelco2.api")
FUEL_TYPES = ("petrol", "diesel", "hybrid", "other")
MIN_MODEL_YEAR, MAX_MODEL_YEAR = 1990, 2030
SAMPLE_ID = "sample"


# --- request bodies -----------------------------------------------------------------------------------------------------------------

class VehicleIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    vehicle_class: str = Field(max_length=40)
    fuel_type: str = Field(default="petrol", max_length=20)
    model_year: int = Field(ge=MIN_MODEL_YEAR, le=MAX_MODEL_YEAR)           # required: it is shown on every report and groups a person's cars
    notes: str = Field(default="", max_length=500)
    keep_raw_days: int = Field(default=0, ge=0, le=30)


class SuggestIn(BaseModel):
    """The header and at most 50 rows of the file, read in the browser. Used to propose a mapping; nothing is stored."""
    model_config = {"extra": "forbid"}
    columns: list[str] = Field(min_length=1, max_length=400)
    sample_rows: list[list[str]] = Field(default_factory=list, max_length=50)


class MappingEntry(BaseModel):
    model_config = {"extra": "forbid"}                       # a field that could carry a value is refused, not ignored
    column: str = Field(min_length=1, max_length=colmap.MAX_NAME)
    unit: str = Field(min_length=1, max_length=16)


class MappingIn(BaseModel):
    model_config = {"extra": "forbid"}
    vehicle_id: str = Field(max_length=64)
    name: str = Field(min_length=1, max_length=80)
    mapping: dict[str, MappingEntry]


class ProfilePatch(BaseModel):
    display_name: str = Field(max_length=80)


class VehiclePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    vehicle_class: str | None = Field(default=None, max_length=40)
    fuel_type: str | None = Field(default=None, max_length=20)
    model_year: int | None = Field(default=None, ge=MIN_MODEL_YEAR, le=MAX_MODEL_YEAR)     # may be left out of a change, but never cleared (a null is refused below)
    notes: str | None = Field(default=None, max_length=500)
    keep_raw_days: int | None = Field(default=None, ge=0, le=30)


class Focus(BaseModel):
    trip_id: str = Field(max_length=80)
    t: float = Field(ge=0, le=1e6)


class ChatIn(BaseModel):
    report_id: str = Field(max_length=64)
    question: str = Field(min_length=1, max_length=500)
    focus: Focus | None = None


class SampleChatIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    focus: Focus | None = None


# --- small pieces ------------------------------------------------------------------------------------------------------------------

class RateLimiter:
    """Sliding window per key, in memory. Good enough for one container; a shared limiter belongs to a multi-instance deployment."""

    def __init__(self):
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, key: str, limit: int, window_s: float = 3600.0) -> None:
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > window_s:
                q.popleft()
            if len(q) >= limit:
                raise ApiError("rate_limited", "You are going a little fast. Please wait a few minutes and try again.", {"retry_after_s": int(window_s - (now - q[0])) + 1})
            q.append(now)


class ArrayCache:
    """A few recently used report arrays; a report's series is read on every chart redraw."""

    def __init__(self, size: int = 6):
        self.size, self.items, self.lock = size, OrderedDict(), threading.Lock()

    def get(self, key, loader):
        with self.lock:
            if key in self.items:
                self.items.move_to_end(key)
                return self.items[key]
        value = loader()
        if value is not None:
            with self.lock:
                self.items[key] = value
                while len(self.items) > self.size:
                    self.items.popitem(last=False)
        return value

    def drop(self, prefix: str) -> None:
        with self.lock:
            for k in [k for k in self.items if k[0] == prefix]:
                del self.items[k]


def _hash8(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()[:8]


def _vehicle_warnings(v: dict) -> list[str]:
    w = []
    if v["fuel_type"] != "petrol":
        w.append("The models were trained on petrol vehicles only, so results for this vehicle are less reliable.")
    if v["vehicle_class"] == "Class I - HEV":
        w.append("For hybrids the model often under-estimates emissions because the engine is off for long stretches. Read the totals as a lower bound.")
    return w


def _check_vehicle_fields(d: dict) -> None:
    if "model_year" in d and d["model_year"] is None:
        raise ApiError("invalid_request", "A vehicle needs a model year. Choose the year it was made; you can change it, but not remove it.", {"field": "model_year"})
    if d.get("vehicle_class") is not None and d["vehicle_class"] not in C.VEHICLE_CLASSES:
        raise ApiError("unsupported_vehicle_class", "Choose one of: " + ", ".join(C.VEHICLE_CLASSES) + ". Class I covers cars up to a family size, HEV means hybrid, Class II is for larger vehicles.",
                       {"allowed": C.VEHICLE_CLASSES})
    if d.get("fuel_type") is not None and d["fuel_type"] not in FUEL_TYPES:
        raise ApiError("invalid_request", "Fuel type must be one of: " + ", ".join(FUEL_TYPES) + ".", {"allowed": list(FUEL_TYPES)})


def _vehicle_out(v: dict) -> dict:
    return {**{k: v[k] for k in ("id", "name", "vehicle_class", "fuel_type", "model_year", "notes", "keep_raw_days", "created_at")}, "warnings": _vehicle_warnings(v)}


def _upload_out(u: dict, reused: bool = False) -> dict:
    return {"upload_id": u["id"], "vehicle_id": u["vehicle_id"], "status": u["status"], "problems": u["problems"], "cleaning_log": u["cleaning_log"],
            "preview": u["preview"], "report_ids": u["report_ids"], "rows": u["rows"], "created_at": u["created_at"], **({"reused": True} if reused else {})}


def _report_summary(r: dict) -> dict:
    f = r["facts"]
    return {"id": r["id"], "vehicle_id": r["vehicle_id"], "upload_id": r["upload_id"], "target": r["target"], "created_at": r["created_at"],
            "headline": f.get("headline"), "tone": f.get("tone"), "totals": f.get("trip_facts", {}).get("totals"), "model_manifest": r["model_manifest"]}


def _report_out(r: dict, trips: list[str]) -> dict:
    return {**_report_summary(r), "facts": r["facts"], "trips": trips}


# --- the app ------------------------------------------------------------------------------------------------------------------------

def create_app(settings: Settings | None = None, verifier: auth_mod.Verifier | None = None, store: Store | None = None,
               models: ServingModels | None = None, client=None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings
        app.state.store = store or build_store(settings)
        app.state.models = models or ServingModels(settings.serving_dir)
        app.state.verifier = verifier or auth_mod.from_settings(settings)
        if settings.auth_mode == "local":
            log.warning("AUTH_MODE=local: there are no passwords. Keep this on your own computer (port published on 127.0.0.1 only).")
        app.state.client = client if client is not None else chat.make_client()
        app.state.jobs = pipeline.Jobs(sync=settings.sync_jobs)
        app.state.limiter, app.state.cache = RateLimiter(), ArrayCache()
        app.state.sample = _load_sample(settings)
        app.state.store.mark_interrupted()
        yield
        app.state.jobs.shutdown()

    app = FastAPI(title="Fuel and CO2 trip analysis API", version=__version__, lifespan=lifespan,
                  description="Upload a driving log, get a plain-language report, explanations and a grounded chat. Errors always use {error: {code, message, details}}.")
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"])
    errors.install(app)

    @app.middleware("http")
    async def request_log(request: Request, call_next):
        rid = uuid.uuid4().hex[:12]
        t0 = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["X-Request-ID"] = rid
            response.headers["X-Content-Type-Options"] = "nosniff"
            if request.url.path.startswith(API):                 # answers about people are never cached; the built web files are (see below)
                response.headers["Cache-Control"] = "no-store"
            return response
        finally:                                                 # structured, and free of file names, questions and tokens
            route = request.scope.get("route")
            log.info(json.dumps({"rid": rid, "method": request.method, "route": getattr(route, "path", "unmatched"), "status": status,
                                 "ms": round((time.perf_counter() - t0) * 1000, 1)}))

    # -- dependencies --
    def S(request: Request) -> Store:
        return request.app.state.store

    def user(request: Request) -> str:
        h = request.headers.get("authorization", "")
        scheme, _, token = h.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise ApiError("unauthorised", "Please sign in to continue.")
        return request.app.state.verifier.user_id(token.strip())

    def vehicle_or_404(request: Request, uid: str, vid: str) -> dict:
        v = S(request).get_vehicle(uid, vid)
        if v is None:
            raise not_found("vehicle")
        return v

    def report_or_404(request: Request, uid: str, rid: str) -> dict:
        r = S(request).get_report(uid, rid)
        if r is None:
            raise not_found("report")
        return r

    def arrays(request: Request, uid: str, rid: str, kind: str):
        a = request.app.state.cache.get((rid, kind), lambda: S(request).load_arrays(uid, rid, kind))
        if a is None:
            raise not_found("report")
        return a

    # -- health and sample (no sign-in) --
    @app.get(f"{API}/health", tags=["public"])
    def health(request: Request):
        m = request.app.state.models
        try:
            database = "ok" if request.app.state.store.ping() else "unreachable"
        except Exception:                                        # a health check must answer, not raise
            database = "unreachable"
        manifest = getattr(m, "manifest", {}) or {}
        return {"status": "ok" if database == "ok" else "degraded", "package_version": __version__, "database": database,
                "store": settings.store, "environment": settings.environment,
                "llm_configured": request.app.state.client is not None,        # a yes or no only, never the key
                "models": m.version()["bundles"], "models_created": manifest.get("created"),
                "sample_available": request.app.state.sample is not None}

    # -- vehicles --
    @app.get(f"{API}/vehicles", tags=["vehicles"])
    def list_vehicles(request: Request, uid: str = Depends(user)):
        return [_vehicle_out(v) for v in S(request).list_vehicles(uid)]

    @app.post(f"{API}/vehicles", status_code=201, tags=["vehicles"])
    def create_vehicle(body: VehicleIn, request: Request, uid: str = Depends(user)):
        _check_vehicle_fields(body.model_dump())
        if len(S(request).list_vehicles(uid)) >= settings.max_vehicles_per_user:
            raise ApiError("rate_limited", f"You can keep up to {settings.max_vehicles_per_user} vehicles. Delete one to add another.")
        return _vehicle_out(S(request).create_vehicle(uid, body.model_dump()))

    @app.patch(API + "/vehicles/{vid}", tags=["vehicles"])
    def patch_vehicle(vid: str, body: VehiclePatch, request: Request, uid: str = Depends(user)):
        changes = body.model_dump(exclude_unset=True)
        _check_vehicle_fields(changes)
        v = S(request).update_vehicle(uid, vid, changes) if changes else S(request).get_vehicle(uid, vid)
        if v is None:
            raise not_found("vehicle")
        return _vehicle_out(v)

    @app.delete(API + "/vehicles/{vid}", status_code=204, tags=["vehicles"])
    def delete_vehicle(vid: str, request: Request, uid: str = Depends(user)):
        if not S(request).delete_vehicle(uid, vid):
            raise not_found("vehicle")
        request.app.state.cache.items.clear()
        return Response(status_code=204)

    # -- column mappings (module 10) --
    def _mapping_out(m: dict) -> dict:
        return {"id": m["id"], "vehicle_id": m["vehicle_id"], "name": m["name"], "mapping": m["mapping"], "created_at": m["created_at"]}

    @app.post(API + "/mappings/suggest", tags=["mappings"])
    def suggest_mapping(body: SuggestIn, request: Request, uid: str = Depends(user)):
        request.app.state.limiter.check(f"suggest:{uid}", 240)
        if any(len(c) > 200 for c in body.columns) or any(len(r) > 400 or any(len(x) > 200 for x in r) for r in body.sample_rows):
            raise ApiError("invalid_request", "A column name or a cell is too long to be part of a log.")
        needed = request.app.state.models.predictor("co2", "estimate").missing_columns(pd.DataFrame())     # every signal the served model reads
        return colmap.suggest(body.columns, body.sample_rows, needed)

    @app.post(API + "/mappings", status_code=201, tags=["mappings"])
    def create_mapping(body: MappingIn, request: Request, uid: str = Depends(user)):
        vehicle_or_404(request, uid, body.vehicle_id)
        try:
            clean = colmap.validate({k: v.model_dump() for k, v in body.mapping.items()})
        except ValueError as exc:
            raise ApiError("invalid_request", str(exc)) from None
        m = S(request).create_mapping(uid, body.vehicle_id, body.name.strip(), clean)
        if m is None:
            raise not_found("vehicle")
        return {"mapping_id": m["id"], **_mapping_out(m)}

    @app.get(API + "/vehicles/{vid}/mappings", tags=["mappings"])
    def list_mappings(vid: str, request: Request, uid: str = Depends(user)):
        vehicle_or_404(request, uid, vid)
        return [_mapping_out(m) for m in S(request).list_mappings(uid, vid)]

    @app.delete(API + "/mappings/{mapping_id}", status_code=204, tags=["mappings"])
    def delete_mapping(mapping_id: str, request: Request, uid: str = Depends(user)):
        if not S(request).delete_mapping(uid, mapping_id):
            raise not_found("mapping")
        return Response(status_code=204)

    # -- uploads --
    @app.post(API + "/vehicles/{vid}/uploads", status_code=202, tags=["uploads"])
    async def upload(vid: str, request: Request, response: Response, file: UploadFile = File(...), mapping_id: str | None = Form(default=None), uid: str = Depends(user)):
        vehicle_or_404(request, uid, vid)
        request.app.state.limiter.check(f"upload:{uid}", settings.upload_rate_per_hour)
        data = await file.read(settings.max_upload_bytes + 1)                 # never holds more than the limit plus one byte
        ingest.check_container(data)
        sha = hashlib.sha256(data).hexdigest()
        mp = None
        if mapping_id:
            mp = S(request).get_mapping(uid, mapping_id)
            if mp is None or str(mp["vehicle_id"]) != str(vid):
                raise not_found("mapping")                                      # someone else's, another vehicle's or deleted: all look the same
        prior = S(request).find_upload(uid, vid, sha, mp["id"] if mp else None)
        if prior is not None:                                                   # same file, same vehicle: the same report, no second analysis
            response.status_code = 200
            return _upload_out(prior, reused=True)
        up = S(request).create_upload(uid, vid, sha, _hash8(file.filename or ""), data)
        if mp:
            S(request).update_upload(uid, up["id"], mapping_id=mp["id"])
        request.app.state.jobs.submit(pipeline.run_upload, S(request), request.app.state.models, settings, uid, up["id"])
        up = S(request).get_upload(uid, up["id"])
        return {"upload_id": up["id"], "status": up["status"]}

    @app.get(API + "/uploads/{upload_id}", tags=["uploads"])
    def get_upload(upload_id: str, request: Request, uid: str = Depends(user)):
        u = S(request).get_upload(uid, upload_id)
        if u is None:
            raise not_found("upload")
        return _upload_out(u)

    # -- reports --
    @app.get(API + "/vehicles/{vid}/reports", tags=["reports"])
    def list_reports(vid: str, request: Request, uid: str = Depends(user)):
        vehicle_or_404(request, uid, vid)
        return [_report_summary(r) for r in S(request).list_reports(uid, vid)]

    @app.get(API + "/reports/{rid}", tags=["reports"])
    def get_report(rid: str, request: Request, uid: str = Depends(user)):
        r = report_or_404(request, uid, rid)
        return _report_out(r, pipeline.trip_ids(arrays(request, uid, rid, "series")))

    @app.get(API + "/reports/{rid}/series", tags=["reports"])
    def get_series(rid: str, request: Request, trip_id: str | None = None, downsample: int = Query(default=1, ge=1, le=60), uid: str = Depends(user)):
        report_or_404(request, uid, rid)
        return _series(arrays(request, uid, rid, "series"), trip_id, downsample)

    @app.get(API + "/reports/{rid}/moment", tags=["reports"])
    def get_moment(rid: str, request: Request, trip_id: str, t: float = Query(ge=0, le=1e6), lime: bool = True, uid: str = Depends(user)):
        r = report_or_404(request, uid, rid)
        return _moment(request, r["target"], arrays(request, uid, rid, "features"), trip_id, t, lime)

    @app.delete(API + "/reports/{rid}", status_code=204, tags=["reports"])
    def delete_report(rid: str, request: Request, uid: str = Depends(user)):
        if not S(request).delete_report(uid, rid):
            raise not_found("report")
        request.app.state.cache.drop(rid)
        return Response(status_code=204)

    @app.get(API + "/compare", tags=["reports"])
    def compare(request: Request, vehicle_id: str, report_ids: str = Query(max_length=2000), uid: str = Depends(user)):
        vehicle_or_404(request, uid, vehicle_id)
        out = []
        for rid in [x for x in report_ids.split(",") if x][:20]:
            r = S(request).get_report(uid, rid)
            if r is None or r["vehicle_id"] != vehicle_id:
                raise not_found("report")
            out.append({**{k: _report_summary(r)[k] for k in ("id", "target", "created_at", "headline", "tone")}, "totals": _report_summary(r)["totals"]})
        return out

    # -- chat --
    def _moment_for(request: Request, target: str, features: dict):
        """"around minute 5" -> the explained moment of the first trip at that minute, or None when the trip is not that long."""
        ids = [str(x) for x in dict.fromkeys(features["trip_id"].tolist())]

        def find(minute: float) -> dict | None:
            sel = features["trip_id"] == ids[0]
            if not ids or not sel.any() or minute * 60 > float(features["elapsed"][sel].max()) + 5:
                return None
            return _moment(request, target, features, ids[0], minute * 60, False)
        return find

    def _answer(request: Request, facts: dict, history: list[dict], question: str, focus: dict | None, fuel_type: str | None = None, moment_for=None) -> dict:
        session = chat.ChatSession(facts, request.app.state.client, fuel_type=fuel_type or "petrol", moment_for=moment_for)
        session.history = [{"role": m["role"], "content": m["content"]} for m in history][-2 * session.max_history:]
        return session.ask(question, focus=focus)

    def _drive_history(request: Request, uid: str, report: dict) -> dict | None:
        """Everything the person has uploaded so far, summarised per car and per month, for "what is my average mileage?" and "is it improving?"."""
        store = S(request)
        vehicles = store.list_vehicles(uid)
        found = {v["id"]: store.list_reports(uid, v["id"]) for v in vehicles}
        return chat_history.build(vehicles, found, report["id"])

    @app.post(API + "/chat", tags=["chat"])
    def post_chat(body: ChatIn, request: Request, uid: str = Depends(user)):
        r = report_or_404(request, uid, body.report_id)
        request.app.state.limiter.check(f"chat:{uid}", settings.chat_rate_per_hour)
        feats = arrays(request, uid, body.report_id, "features")
        focus = None
        if body.focus:
            focus = _moment(request, r["target"], feats, body.focus.trip_id, body.focus.t, False)
        history = S(request).list_messages(uid, body.report_id, limit=2 * 6)
        vehicle = S(request).get_vehicle(uid, r["vehicle_id"]) or {}
        facts = {**r["facts"], "history": _drive_history(request, uid, r)}
        res = _answer(request, facts, history, body.question, focus, vehicle.get("fuel_type"), _moment_for(request, r["target"], feats))
        S(request).add_message(uid, body.report_id, "user", body.question)
        m = S(request).add_message(uid, body.report_id, "assistant", res["answer"], res["source"], res["ungrounded"])
        return {"answer": res["answer"], "source": res["source"], "ungrounded": res["ungrounded"], "first_attempt_ok": res["first_attempt_ok"], "attempts": res["attempts"],
                "message_id": m["id"], "suggestions": res["suggestions"]}

    @app.get(API + "/reports/{rid}/chat", tags=["chat"])
    def get_chat(rid: str, request: Request, uid: str = Depends(user)):
        report_or_404(request, uid, rid)
        return [{k: m[k] for k in ("id", "role", "content", "source", "created_at")} for m in S(request).list_messages(uid, rid)]

    # -- account --
    @app.delete(API + "/account", tags=["account"])
    def delete_account(request: Request, uid: str = Depends(user)):
        counts = S(request).delete_account_data(uid)
        request.app.state.cache.items.clear()
        receipt = {"deleted": counts}
        if settings.supabase_url and settings.supabase_service_key and settings.auth_mode not in ("dev", "local"):
            try:
                receipt["sign_in_account_deleted"] = delete_auth_user(settings.supabase_url, settings.supabase_service_key, uid)
            except Exception:          # the data is gone either way; say so rather than fail the whole request
                log.exception("auth user deletion failed")
                receipt["sign_in_account_deleted"] = False
                receipt["note"] = "Your data was deleted, but the sign-in account could not be removed just now. Please try again or contact support."
        return receipt

    @app.get(API + "/me", tags=["account"])
    def me(request: Request, uid: str = Depends(user)):
        p = S(request).get_profile(uid) or {"id": uid, "display_name": "", "created_at": None}
        return {"id": uid, "display_name": p["display_name"], "created_at": p["created_at"]}

    @app.patch(API + "/me", tags=["account"])
    def update_me(body: ProfilePatch, request: Request, uid: str = Depends(user)):
        p = S(request).update_profile(uid, body.display_name.strip())
        return {"id": uid, "display_name": p["display_name"], "created_at": p["created_at"]}

    # -- sample (public, read-only) --
    def sample_or_404(request: Request) -> dict:
        s = request.app.state.sample
        if s is None:
            raise ApiError("not_found", "The sample trip is not installed on this server.")
        return s

    def client_key(request: Request) -> str:
        fwd = request.headers.get("x-forwarded-for", "")
        return _hash8((fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")))

    @app.get(f"{API}/sample", tags=["public"])
    def sample(request: Request):
        s = sample_or_404(request)
        return _report_out(s["report"], pipeline.trip_ids(s["series"]))

    @app.get(f"{API}/sample/series", tags=["public"])
    def sample_series(request: Request, trip_id: str | None = None, downsample: int = Query(default=1, ge=1, le=60)):
        return _series(sample_or_404(request)["series"], trip_id, downsample)

    @app.get(f"{API}/sample/moment", tags=["public"])
    def sample_moment(request: Request, trip_id: str, t: float = Query(ge=0, le=1e6), lime: bool = True):
        s = sample_or_404(request)
        return _moment(request, s["report"]["target"], s["features"], trip_id, t, lime)

    @app.post(f"{API}/sample/chat", tags=["public"])
    def sample_chat(body: SampleChatIn, request: Request):
        s = sample_or_404(request)
        request.app.state.limiter.check(f"samplechat:{client_key(request)}", settings.sample_chat_rate_per_hour)
        focus = _moment(request, s["report"]["target"], s["features"], body.focus.trip_id, body.focus.t, False) if body.focus else None
        res = _answer(request, s["report"]["facts"], [], body.question, focus, "petrol", _moment_for(request, s["report"]["target"], s["features"]))   # no stored history for anonymous visitors
        return {"answer": res["answer"], "source": res["source"], "ungrounded": res["ungrounded"], "first_attempt_ok": res["first_attempt_ok"], "attempts": res["attempts"],
                "suggestions": res["suggestions"]}

    # -- the web app (only when a build is present) --
    if settings.web_dist is not None and (settings.web_dist / "index.html").exists():
        dist = settings.web_dist.resolve()
        index = dist / "index.html"

        @app.get("/{path:path}", include_in_schema=False)
        def web(path: str):
            if path.startswith("api/") or path == "api":
                raise not_found("page")
            target = (dist / path).resolve()
            if path and target.is_file() and dist in target.parents:       # a built file (hashed names under assets/ are cached for a year)
                headers = {"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else {"Cache-Control": "no-cache"}
                return FileResponse(target, headers=headers)
            return FileResponse(index, headers={"Cache-Control": "no-cache"})   # a page of the single-page app

    return app


# --- shared route helpers ----------------------------------------------------------------------------------------------------------

def _series(series: dict, trip_id: str | None, downsample: int) -> dict:
    ids = pipeline.trip_ids(series)
    trip_id = trip_id or (ids[0] if ids else None)
    if trip_id not in ids:
        raise not_found("trip")
    out = pipeline.downsample(series, trip_id, downsample)
    return {"trip_id": trip_id, "downsample": downsample, "baseline_source": str(series["baseline_source"]), "trips": ids, **out}


def _moment(request: Request, target: str, features: dict, trip_id: str, t: float, lime: bool) -> dict:
    try:
        return pipeline.moment(request.app.state.models, target, features, trip_id, t, lime)
    except KeyError:
        raise not_found("trip") from None


def _load_sample(settings: Settings) -> dict | None:
    d = settings.sample_dir
    if not (d / "facts.json").exists():
        return None
    manifest = json.loads((d / "manifest.json").read_text()) if (d / "manifest.json").exists() else {}
    facts = json.loads((d / "facts.json").read_text())
    with np.load(d / "series.npz", allow_pickle=False) as z:
        series = {k: z[k] for k in z.files}
    with np.load(d / "features.npz", allow_pickle=False) as z:
        features = {k: z[k] for k in z.files}
    report = {"id": SAMPLE_ID, "vehicle_id": SAMPLE_ID, "upload_id": SAMPLE_ID, "target": manifest.get("target", "co2"), "created_at": manifest.get("created_at", ""),
              "facts": facts, "model_manifest": manifest.get("model_manifest", {})}
    return {"report": report, "series": series, "features": features}


def app_factory() -> FastAPI:                                  # `uvicorn fuelco2_api.app:app_factory --factory`
    return create_app()
