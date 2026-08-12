import pytest
from unittest.mock import AsyncMock, patch
from auth.simple_auth import login
from fastapi import HTTPException

@pytest.mark.anyio
async def test_login_timing_attack_protection(monkeypatch):
    # Mock execute_query to return no rows (badge not found)
    async def mock_execute_query_empty(*args, **kwargs):
        return []

    # Mock execute_query to return a valid row
    async def mock_execute_query_valid(*args, **kwargs):
        return [{
            "EmployeeID": 1,
            "KGID": "1234567",
            "FirstName": "Test",
            "role": "officer",
            "UnitID": 101,
            "password_hash": "$2b$12$W0REyqYMEPRtm.AWLyqVEu2mbipBQzwmoo9QPRQqsbPbo5.L/uUYa",
            "rank": "Inspector",
            "UnitName": "HQ"
        }]

    # We will spy on bcrypt.checkpw to verify it is called in both scenarios.
    import bcrypt
    checkpw_calls = []
    
    orig_checkpw = bcrypt.checkpw
    def spy_checkpw(password_bytes, hashed_bytes):
        checkpw_calls.append((password_bytes, hashed_bytes))
        return orig_checkpw(password_bytes, hashed_bytes)

    monkeypatch.setattr(bcrypt, "checkpw", spy_checkpw)

    # Case 1: Badge number does not exist
    monkeypatch.setattr("db.connection.execute_query", mock_execute_query_empty)
    
    with pytest.raises(HTTPException) as exc_info:
        await login("non_existent_badge", "some_password")
    assert exc_info.value.status_code == 401
    assert len(checkpw_calls) == 1
    # Check that checkpw was called with the dummy hash
    assert checkpw_calls[-1][1] == b"$2b$12$W0REyqYMEPRtm.AWLyqVEu2mbipBQzwmoo9QPRQqsbPbo5.L/uUYa"

    # Case 2: Badge number exists but password is wrong
    monkeypatch.setattr("db.connection.execute_query", mock_execute_query_valid)
    
    with pytest.raises(HTTPException) as exc_info:
        await login("1234567", "wrong_password")
    assert exc_info.value.status_code == 401
    assert len(checkpw_calls) == 2
    # Check that checkpw was called with the user's stored hash
    assert checkpw_calls[-1][1] == b"$2b$12$W0REyqYMEPRtm.AWLyqVEu2mbipBQzwmoo9QPRQqsbPbo5.L/uUYa"
