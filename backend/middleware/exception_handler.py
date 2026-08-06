"""
Global Exception Handling Middleware — enhances Operability & Diagnostic Clarity.

Catches unhandled exceptions across all FastAPI routes, logs detailed tracebacks
to stderr for monitoring, and returns structured, secure JSON error payloads
without leaking sensitive internal stack traces to the client.
"""

import sys
import traceback
from datetime import datetime, timezone

from fastapi import Request
from fastapi.exceptions import HTTPException
from fastapi.responses import ORJSONResponse


def _log(msg: str) -> None:
    print(f"[ErrorHandler] {msg}", file=sys.stderr, flush=True)


async def http_exception_handler(request: Request, exc: HTTPException) -> ORJSONResponse:
    """
    Format standard FastAPI/Starlette HTTPExceptions (like 404 Not Found)
    into structured, API-compliant JSON payloads.
    """
    path = request.url.path
    status_code = exc.status_code
    error_code = "NotFound" if status_code == 404 else "HttpException"
    
    return ORJSONResponse(
        status_code=status_code,
        content={
            "error": error_code,
            "message": exc.detail or "The requested resource could not be found.",
            "detail": exc.detail or "The requested resource could not be found.",
            "path": path,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
    )


async def global_exception_handler(request: Request, exc: Exception) -> ORJSONResponse:
    """
    Catch-all exception handler for FastAPI app.
    Translates unexpected exceptions into clean 500 Internal Server Error payloads.
    """
    path = request.url.path
    method = request.method
    _log(f"Unhandled Exception on {method} {path}: {exc}")
    traceback.print_exc(file=sys.stderr)

    return ORJSONResponse(
        status_code=500,
        content={
            "error": "InternalServerError",
            "message": "An internal server error occurred. The incident has been logged.",
            "path": path,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
    )
