import pytest
from auth.login_rate_limiter import check_login_attempt, record_failed_attempt, reset_login_attempts
from auth.captcha_verifier import verify_recaptcha_token


@pytest.mark.anyio
async def test_recaptcha_verifier_invalid_token():
    # Empty token returns False
    res = await verify_recaptcha_token("")
    assert res is False

    res_none = await verify_recaptcha_token(None)
    assert res_none is False


@pytest.mark.anyio
async def test_login_rate_limiter_thresholds():

    ip = "192.168.1.50"
    badge = "TEST_BADGE_999"

    # Reset initial state
    await reset_login_attempts(ip, badge)

    # Initial check — clean state
    res1 = await check_login_attempt(ip, badge)
    assert res1.allowed is True
    assert res1.captcha_required is False

    # Simulate 3 failed attempts
    for _ in range(3):
        await record_failed_attempt(ip, badge)

    # 4th check — CAPTCHA should now be required!
    res2 = await check_login_attempt(ip, badge)
    assert res2.allowed is True
    assert res2.captcha_required is True

    # Reset after successful login
    await reset_login_attempts(ip, badge)

    res3 = await check_login_attempt(ip, badge)
    assert res3.allowed is True
    assert res3.captcha_required is False
