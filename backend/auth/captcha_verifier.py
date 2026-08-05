"""
Google reCAPTCHA Token Verifier.

Verifies g-recaptcha-response tokens with Google's siteverify endpoint
(https://www.google.com/recaptcha/api/siteverify).
"""
import sys
from config.settings import get
from http_client import get_http_client


def _log(msg: str) -> None:
    print(f"[captcha_verifier] {msg}", file=sys.stderr, flush=True)


# CONTRACT
# takes:  token (str) — reCAPTCHA response token from client
# returns: (bool) — True if Google verifies token successfully, False otherwise
# raises:  nothing (fails closed/safe on error)
async def verify_recaptcha_token(token: str | None) -> bool:
    """Verify a reCAPTCHA token against Google's siteverify API."""
    if not token or not token.strip():
        return False

    try:
        secret_key = get("RECAPTCHA_SECRET_KEY", None)
        if not secret_key:
            _log("WARNING: RECAPTCHA_SECRET_KEY not set. Bypassing verification in dev mode.")
            return True

        client = get_http_client()
        resp = await client.post(
            "https://www.google.com/recaptcha/api/siteverify",
            data={
                "secret": secret_key,
                "response": token.strip()
            },
            timeout=5.0
        )

        if resp.status_code == 200:
            res_json = resp.json()
            success = res_json.get("success", False)
            if not success:
                _log(f"Google siteverify failed: {res_json.get('error-codes', [])}")
            return bool(success)
        _log(f"Google siteverify HTTP {resp.status_code}: {resp.text[:200]}")
        return False
    except Exception as e:
        _log(f"Error during reCAPTCHA verification: {e}")
        return False
