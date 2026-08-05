"""
Multi-Point Dataflow Verification Suite for Text-to-Speech (TTS) Synthesis & Native C++ Normalizer.

Verifies every intermediate stage from text normalization to Zia TTS audio synthesis:
1. Native C++ Speech Normalizer (`native_speech_normalizer.so`) Abbreviation Expansion
2. Native C++ Speech Normalizer Number & Year Conversion (`42` -> `forty-two`, `2024` -> `twenty twenty-four`)
3. Markdown Table & Symbol Stripping for Speech Synthesis
4. Kannada-to-English Auto-Translation for Multilingual TTS Briefings
5. HTTP POST `/api/voice/speak` Text-to-Speech Synthesis Endpoint (routers/voice.py)
6. Graceful HTTP 502 Fallback on Zia TTS Failures (routers/voice.py)
"""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from fastapi.testclient import TestClient

from main import app
from zia.zia_service import VoiceError
from voice.zia_voice import (
    normalize_speech_text,
    synthesize_speech,
)
from auth.simple_auth import create_access_token


@pytest.fixture
def auth_token():
    return create_access_token(
        officer_id=3,
        badge_number="5823641",
        role="investigator",
        unit_id=19,
        unit_name="Koramangala PS",
    )


def test_point1_cpp_normalizer_abbreviation_expansion():
    """Point 1: Verify C++ normalizer expands police station codes (KOR, FIR, BTM, HSR)."""
    raw_text = "Case registered at KOR PS under FIR 42."
    normalized = normalize_speech_text(raw_text)
    assert "Koramangala" in normalized
    assert "F I R" in normalized


def test_point2_cpp_normalizer_number_and_year_expansion():
    """Point 2: Verify C++ normalizer converts numbers and years to natural spoken words."""
    raw_text = "Case 42 of 2024 registered in 2000."
    normalized = normalize_speech_text(raw_text)
    assert "forty-two" in normalized
    assert "twenty twenty-four" in normalized
    assert "two thousand" in normalized


def test_point3_cpp_normalizer_markdown_stripping():
    """Point 3: Verify C++ normalizer strips markdown tables, symbols, and formatting."""
    raw_text = "### Case Summary\n| ID | Status |\n|---|---|\n| 1 | Open |\n*Bold text*"
    normalized = normalize_speech_text(raw_text)
    assert "#" not in normalized
    assert "*" not in normalized
    assert "Case Summary" in normalized


@pytest.mark.anyio
async def test_point4_kannada_translation_before_tts():
    """Point 4: Verify synthesize_speech translates Kannada text to English before Zia TTS."""
    kn_input = "ನನ್ನ ಠಾಣೆಯ ವರದಿ"
    en_translation = "Report of my station"
    dummy_wav = b"RIFF1234WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00"

    with patch("voice.zia_voice.translate_to_english", new=AsyncMock(return_value=en_translation)) as mock_trans, \
         patch("voice.zia_voice.get_http_client") as mock_client:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.content = dummy_wav
        mock_client.return_value.post = AsyncMock(return_value=mock_resp)

        audio_bytes = await synthesize_speech(kn_input, language="kn")
        assert audio_bytes == dummy_wav
        mock_trans.assert_awaited_once_with(kn_input, source_language="kn")


def test_point5_http_speak_endpoint_success(auth_token):
    """Point 5: Verify POST /api/voice/speak returns audio/wav audio bytes."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {auth_token}"}
    payload = {"text": "Show open cases at Koramangala station", "language": "en"}
    dummy_wav = b"RIFF1234WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00"

    with patch("routers.voice.synthesize_speech_grpc", new=AsyncMock(return_value=dummy_wav)):
        response = client.post("/api/voice/speak", headers=headers, json=payload)
        assert response.status_code == 200
        assert response.headers["content-type"] == "audio/wav"
        assert response.content == dummy_wav


def test_point6_http_speak_graceful_502_error_fallback(auth_token):
    """Point 6: Verify TTS failures raise clean HTTP 502 allowing frontend UI to degrade gracefully."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {auth_token}"}
    payload = {"text": "Fail test text", "language": "en"}

    with patch("routers.voice.synthesize_speech_grpc", side_effect=VoiceError("Zia TTS cloud service down")):
        response = client.post("/api/voice/speak", headers=headers, json=payload)
        assert response.status_code == 502
        res_json = response.json()
        assert "detail" in res_json
        assert "Speech synthesis unavailable" in res_json["detail"]
