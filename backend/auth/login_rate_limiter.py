"""
Login brute-force rate limiter & CAPTCHA trigger.
Accelerated with Catalyst Cache segment persistence across AppSail worker instances.

Keyed by composite fingerprint: (Client IP + Badge Number).
Triggers CAPTCHA after 3 failed attempts; Progressive lockout after 10 failed attempts.
"""

import sys
import time
from dataclasses import dataclass

CAPTCHA_THRESHOLD = 3      # Failed attempts before CAPTCHA required
MAX_ATTEMPTS = 10          # Failed attempts before progressive lockout
WINDOW_HOURS = 1           # 1-hour expiry in Catalyst Cache

_local_memory_fallback: dict[str, dict] = {}


def _log(msg: str) -> None:
    print(f"[login_rate_limiter] {msg}", file=sys.stderr, flush=True)


@dataclass
class LoginRateLimitResult:
    """Outcome of a login attempt check."""
    allowed: bool
    captcha_required: bool
    retry_after_seconds: int


def _make_cache_key(ip: str, badge_number: str) -> str:
    clean_ip = (ip or "127.0.0.1").strip().replace(":", "_")
    clean_badge = (badge_number or "unknown").strip().lower()
    return f"login_fail_{clean_ip}_{clean_badge}"


async def check_login_attempt(ip: str, badge_number: str) -> LoginRateLimitResult:
    """
    Check failed login attempt status for composite key (IP + Badge).
    Returns whether attempt is allowed, whether CAPTCHA is required, and retry_after seconds.
    """
    key = _make_cache_key(ip, badge_number)
    count = 0
    window_start = time.time()

    try:
        from db.cache_client import get_value
        val = await get_value(key)
        if val is not None:
            parts = str(val).split(":")
            count = int(parts[0])
            if len(parts) > 1:
                window_start = float(parts[1])
        else:
            entry = _local_memory_fallback.get(key)
            if entry:
                count = entry["count"]
                window_start = entry["window_start"]
    except Exception as e:
        _log(f"[FALLBACK] Login Rate Limiter: Catalyst Cache read failed ({e}). Using in-memory rate limit fallback.")
        entry = _local_memory_fallback.get(key)
        if entry:
            count = entry["count"]
            window_start = entry["window_start"]

    now = time.time()
    elapsed = now - window_start

    # Reset counter if 1 hour has passed since the first failure
    if elapsed >= 3600:
        count = 0
        window_start = now
        elapsed = 0

    # Check hard lockout threshold
    if count >= MAX_ATTEMPTS:
        retry_after = max(1, int(3600 - elapsed))
        return LoginRateLimitResult(
            allowed=False,
            captcha_required=True,
            retry_after_seconds=retry_after
        )

    # Check CAPTCHA requirement threshold
    captcha_required = count >= CAPTCHA_THRESHOLD

    return LoginRateLimitResult(
        allowed=True,
        captcha_required=captcha_required,
        retry_after_seconds=0
    )


async def record_failed_attempt(ip: str, badge_number: str) -> None:
    """Increment failed login attempt count in Catalyst Cache."""
    key = _make_cache_key(ip, badge_number)
    count = 0
    now = time.time()
    window_start = now

    try:
        from db.cache_client import get_value, put_value
        val = await get_value(key)
        if val is not None:
            parts = str(val).split(":")
            count = int(parts[0])
            if len(parts) > 1:
                window_start = float(parts[1])

        # If window has expired, reset count and set window start to now
        if now - window_start >= 3600:
            count = 0
            window_start = now

        new_count = count + 1
        new_val = f"{new_count}:{window_start}"
        success = await put_value(key, new_val, expiry_in_hours=WINDOW_HOURS)
        if not success:
            entry = _local_memory_fallback.get(key, {"count": count, "window_start": window_start})
            if now - entry["window_start"] >= 3600:
                entry["count"] = 0
                entry["window_start"] = now
            entry["count"] += 1
            _local_memory_fallback[key] = entry
    except Exception as e:
        _log(f"[FALLBACK] Login Rate Limiter: Catalyst Cache write failed ({e}). Recording attempt in local memory.")
        entry = _local_memory_fallback.get(key, {"count": 0, "window_start": now})
        if now - entry["window_start"] >= 3600:
            entry["count"] = 0
            entry["window_start"] = now
        entry["count"] += 1
        _local_memory_fallback[key] = entry


async def reset_login_attempts(ip: str, badge_number: str) -> None:
    """Clear failed login attempts on successful authentication."""
    key = _make_cache_key(ip, badge_number)
    _local_memory_fallback.pop(key, None)
    try:
        from db.cache_client import delete_value
        await delete_value(key)
    except Exception as e:
        _log(f"[FALLBACK] Login Rate Limiter: Catalyst Cache delete failed ({e}). Clearing local memory entry.")
        _local_memory_fallback.pop(key, None)

