"""
Simple JWT auth for local development.
REPLACE with Catalyst Authentication before production deployment.

The `get_current_officer` dependency is the only thing routes touch â€” swapping
the implementation here requires zero route changes.
"""

import asyncio
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Depends, HTTPException, status, Query, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from pydantic import BaseModel

from config.settings import get

TOKEN_EXPIRE_HOURS = 24
ALGORITHM = "HS256"

# auto_error=False so we can produce a friendlier 401 ourselves and so the
# SSE route can fall back to a `?token=` query parameter (EventSource can't
# set custom headers).
_security = HTTPBearer(auto_error=False)


class OfficerContext(BaseModel):
    officer_id: int | None = None
    badge_number: str | None = None
    role: str | None = None
    unit_id: int | None = None
    unit_name: str | None = None

    def __getitem__(self, item):
        return getattr(self, item)

    def get(self, item, default=None):
        return getattr(self, item, default)


# CONTRACT
# takes:  officer_id (int | OfficerContext) — EmployeeID or OfficerContext model, badge_number (str | None) — KGID identifier,
#          role (str | None) — employee role, unit_id (int | None) — station UnitID, unit_name (str | None) — station display name
# returns: (str) — signed JWT token with 24-hour expiry
# raises:  nothing
def create_access_token(
    officer_id: int | OfficerContext,
    badge_number: str | None = None,
    role: str | None = None,
    unit_id: int | None = None,
    unit_name: str | None = None,
) -> str:
    """
    Sign a JWT carrying EmployeeID (as officer_id), KGID (as badge_number), role,
    the officer's station (unit_id / unit_name), and a 24-hour expiry.

    Can accept a single OfficerContext model instance as the first argument,
    or individual parameters for backward-compatibility with tests.
    """
    if isinstance(officer_id, OfficerContext):
        officer = officer_id
        o_id = officer.officer_id
        b_num = officer.badge_number
        r = officer.role
        u_id = officer.unit_id
        u_name = officer.unit_name
    else:
        o_id = officer_id
        b_num = badge_number
        r = role
        u_id = unit_id
        u_name = unit_name

    expire = datetime.now(timezone.utc) + timedelta(hours=TOKEN_EXPIRE_HOURS)
    payload = {
        "officer_id": o_id,
        "badge_number": b_num,
        "role": r,
        "unit_id": u_id,
        "unit_name": u_name,
        "exp": expire,
    }
    return jwt.encode(payload, get("APP_SECRET_KEY"), algorithm=ALGORITHM)


# CONTRACT
# takes:  detail (str) — error message for the 401 response
# returns: (HTTPException) — configured 401 HTTP exception with WWW-Authenticate header
# raises:  nothing
def _unauthorized(detail: str = "Invalid or expired token. Please log in again.") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


# CONTRACT
# takes:  token (str) — JWT string to verify
# returns: (dict) — decoded JWT payload
# raises:  HTTPException — when token is missing, invalid, or expired (401)
def verify_token(token: str) -> dict:
    """
    Verify JWT signature and expiry. Returns the decoded payload.
    Raises HTTP 401 on any failure.
    """
    if not token:
        raise _unauthorized("Missing token.")
    try:
        return jwt.decode(token, get("APP_SECRET_KEY"), algorithms=[ALGORITHM])
    except JWTError:
        raise _unauthorized()


# CONTRACT
# takes:  credentials (HTTPAuthorizationCredentials | None) — Bearer token from Authorization header
# returns: (OfficerContext) — validated OfficerContext model instance
# raises:  HTTPException — when no credentials or token invalid (401)
async def get_current_officer(
    credentials: HTTPAuthorizationCredentials | None = Depends(_security),
) -> OfficerContext:
    """
    Dependency for protected routes that receive the token in the
    `Authorization: Bearer ...` header. Returns the decoded payload.
    """
    if credentials is None or not credentials.credentials:
        raise _unauthorized("Missing Authorization header.")
    payload = verify_token(credentials.credentials)
    return OfficerContext(**payload)


# CONTRACT
# takes:  request (Request) — the incoming HTTP request, credentials (HTTPAuthorizationCredentials | None) — Bearer token from header, token (str | None) — fallback JWT from query param
# returns: (OfficerContext) — validated OfficerContext model instance
# raises:  HTTPException — when no token found in header or query param (401)
async def get_current_officer_sse(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_security),
    token: str | None = Query(default=None),
) -> OfficerContext:
    """
    Same as `get_current_officer` but accepts a `?token=...` query param as a
    fallback so browser EventSource clients (which can't set headers) can
    authenticate the SSE stream endpoint.

    Order of precedence:
      1. Authorization header (Bearer)
      2. ?token=... query parameter
    """
    if credentials and credentials.credentials:
        payload = verify_token(credentials.credentials)
        return OfficerContext(**payload)
    if token:
        payload = verify_token(token)
        return OfficerContext(**payload)
    raise _unauthorized("Missing token.")


# CONTRACT
# takes:  badge_number (str) — employee KGID, password (str) — plaintext password to verify
# returns: (dict) — {"access_token": str, "officer": {...}} with JWT and officer info
# raises:  HTTPException — when credentials are invalid or employee not found (401)
async def login(badge_number: str, password: str) -> dict:
    """
    Authenticate an employee.
    Lookup is by `KGID` against the `Employee` table. Password is verified
    against the bcrypt hash in `Employee.password_hash` (see
    backend/migrate_password_hash.py — every officer's password is currently
    KGID+"123", now stored hashed instead of re-derived from the formula on
    every login; officer-chosen passwords are a future step).
    Returns: {"access_token": str, "officer": {...}} on success.
    Raises HTTP 401 on bad credentials.
    """
    from db.connection import execute_query  # avoid circular import at module load

    if not badge_number or not password:
        raise _unauthorized("Invalid badge number or password.")

    rows = await execute_query(
        "SELECT e.EmployeeID, e.KGID, e.FirstName, e.role, e.UnitID, e.password_hash, "
        "       r.RankName AS `rank`, u.UnitName "
        "FROM Employee AS e "
        "LEFT JOIN `Rank` AS r ON e.RankID = r.RankID "
        "LEFT JOIN Unit AS u ON u.UnitID = e.UnitID "
        "WHERE e.KGID = %s AND e.is_active = TRUE",
        (badge_number,),
    )

    # To prevent username/badge number enumeration timing attacks, we must always perform
    # a password check (bcrypt verification), even if the badge number doesn't exist.
    # We use a dummy hash when the officer is not found or has no password hash.
    # Generated with bcrypt.hashpw(b"dummy_password", bcrypt.gensalt(12))
    dummy_hash = "$2b$12$W0REyqYMEPRtm.AWLyqVEu2mbipBQzwmoo9QPRQqsbPbo5.L/uUYa"

    if rows:
        employee = rows[0]
        stored_hash = employee.get("password_hash") or dummy_hash
        user_exists = True
    else:
        employee = None
        stored_hash = dummy_hash
        user_exists = False

    # bcrypt.checkpw is deliberately slow (CPU-bound, ~100-300ms) and has no
    # async variant. Running it directly here would block the whole event
    # loop for that duration — offload it to a worker thread instead.
    try:
        password_correct = await asyncio.to_thread(
            bcrypt.checkpw, password.encode("utf-8"), stored_hash.encode("utf-8")
        )
    except ValueError:
        password_correct = False

    if not user_exists or not password_correct:
        raise _unauthorized("Invalid badge number or password.")

    officer_context = OfficerContext(
        officer_id=employee["EmployeeID"],
        badge_number=employee["KGID"],
        role=employee["role"] or "",
        unit_id=employee.get("UnitID"),
        unit_name=employee.get("UnitName") or "",
    )
    token = create_access_token(officer_context)

    from routers.auth import OfficerInfo
    officer_info = OfficerInfo(
        officer_id=employee["EmployeeID"],
        badge_number=employee["KGID"],
        full_name=employee["FirstName"] or "",
        rank=employee["rank"] or "",
        role=employee["role"] or "",
        unit_id=employee.get("UnitID"),
        unit_name=employee.get("UnitName") or "",
    )

    return {
        "access_token": token,
        "officer": officer_info,
    }

