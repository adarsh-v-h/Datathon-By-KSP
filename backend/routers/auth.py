"""
Authentication routes. /api/auth/login issues JWTs that protect every other
route via auth.simple_auth.get_current_officer.
Integrates reCAPTCHA token verification & Catalyst Cache login protection.
"""

import sys
import asyncio

from fastapi import APIRouter, HTTPException, Request, BackgroundTasks
from pydantic import BaseModel, Field

from auth.login_rate_limiter import check_login_attempt, record_failed_attempt, reset_login_attempts
from auth.captcha_verifier import verify_recaptcha_token
from auth.simple_auth import login
from llm.client import ping_model
from zia.zia_service import ping_zia

router = APIRouter()


class LoginRequest(BaseModel):
    badge_number: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)
    recaptcha_token: str | None = Field(None, description="Google reCAPTCHA token when required")


class OfficerInfo(BaseModel):
    officer_id: int
    badge_number: str
    full_name: str
    rank: str
    role: str = ""
    unit_id: int | None = None
    unit_name: str = ""


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    officer: OfficerInfo


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


@router.post("/api/auth/login", response_model=LoginResponse)
async def login_route(
    payload: LoginRequest,
    req: Request,
    background_tasks: BackgroundTasks,
) -> LoginResponse:
    """
    Validate credentials and issue a JWT.

    Rate limited per (Client IP + Badge Number) via Catalyst Cache segment.
    Requires reCAPTCHA token after 3 failed attempts; hard lockout after 10.
    """
    # Extract client IP
    client_ip = req.headers.get("x-forwarded-for") or (req.client.host if req.client else "127.0.0.1")
    if "," in client_ip:
        client_ip = client_ip.split(",")[0].strip()

    limit_result = await check_login_attempt(client_ip, payload.badge_number)
    if not limit_result.allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many failed login attempts. Account temporarily locked.",
            headers={"Retry-After": str(limit_result.retry_after_seconds)},
        )

    if limit_result.captcha_required:
        if not payload.recaptcha_token:
            raise HTTPException(
                status_code=400,
                detail="CAPTCHA verification required due to recent failed login attempts.",
                headers={"X-Captcha-Required": "true"},
            )
        valid = await verify_recaptcha_token(payload.recaptcha_token)
        if not valid:
            raise HTTPException(
                status_code=400,
                detail="reCAPTCHA verification failed. Please try again.",
                headers={"X-Captcha-Required": "true"},
            )

    try:
        result = await login(payload.badge_number, payload.password)
    except HTTPException as http_ex:
        await record_failed_attempt(client_ip, payload.badge_number)
        raise http_ex
    except Exception as e:
        await record_failed_attempt(client_ip, payload.badge_number)
        _log(f"login_route unexpected error: {e}")
        raise HTTPException(status_code=503, detail="Login service unavailable.")

    # Successful login: clear failure counter in Catalyst Cache
    await reset_login_attempts(client_ip, payload.badge_number)

    # Pre-warm LLM models and Zia voice services non-blockingly (fire-and-forget)
    background_tasks.add_task(ping_model, "MODEL_SQL")
    background_tasks.add_task(ping_model, "MODEL_ANSWER")
    background_tasks.add_task(ping_zia)

    officer_val = result["officer"]
    if not isinstance(officer_val, OfficerInfo):
        officer_val = OfficerInfo(**officer_val)

    return LoginResponse(
        access_token=result["access_token"],
        officer=officer_val,
    )


@router.post("/api/auth/logout")
async def logout_route() -> dict:
    return {"message": "Logged out successfully."}
