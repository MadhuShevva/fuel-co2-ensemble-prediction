"""One error shape for the whole API: {"error": {"code", "message", "details"}} with plain-language messages."""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from fuelco2.ingest import CODES, IngestError

STATUS = {"unauthorised": 401, "not_found": 404, "too_large": 413, "not_csv": 415, "missing_columns": 422, "bad_sampling_rate": 422,
          "too_few_rows": 422, "unsupported_vehicle_class": 422, "rate_limited": 429, "internal": 500, "invalid_request": 422,
          "bad_numbers": 422, "too_many_out_of_range": 422, "no_movement": 422, "constant_signal": 422}
assert set(STATUS) == set(CODES)


class ApiError(Exception):
    def __init__(self, code: str, message: str, details: dict | None = None, status: int | None = None):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details or {}
        self.status = status or STATUS[code]


def body(code: str, message: str, details: dict | None = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details or {}}}


def not_found(what: str = "item") -> ApiError:
    # the same answer for "does not exist" and "belongs to someone else": a 403 would confirm that the id exists
    return ApiError("not_found", f"We could not find that {what}.")


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(_: Request, exc: ApiError):
        return JSONResponse(body(exc.code, exc.message, exc.details), status_code=exc.status)

    @app.exception_handler(IngestError)
    async def _ingest(_: Request, exc: IngestError):
        return JSONResponse(body(exc.code, exc.message, exc.details), status_code=STATUS[exc.code])

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(x) for x in first.get("loc", []) if x != "body")
        return JSONResponse(body("invalid_request", f"The request is not valid{': ' + where if where else ''}. Check the value and try again.",
                                 {"fields": [".".join(str(x) for x in e.get("loc", [])) for e in exc.errors()][:10]}), status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        code = {401: "unauthorised", 404: "not_found", 429: "rate_limited"}.get(exc.status_code, "invalid_request" if exc.status_code < 500 else "internal")
        msg = {"unauthorised": "Please sign in to continue.", "not_found": "We could not find that page.", "rate_limited": "Too many requests. Please wait a little and try again."}.get(
            code, "The request could not be completed.")
        return JSONResponse(body(code, msg), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):                 # never leak a stack trace or a path to a user
        return JSONResponse(body("internal", "Something went wrong on our side. Please try again; if it keeps happening, contact support."), status_code=500)
