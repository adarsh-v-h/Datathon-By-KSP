"""
Multi-Point Dataflow Verification Suite for Multilingual Speech-to-Text (STT) Service.

Verifies every intermediate stage from multipart audio upload to transcript & translation delivery:
1. Hallucination Filtering & Raw Transcript Extraction (_extract_transcript in zia/zia_service.py)
2. Audio Format Normalization & FFmpeg WAV Verification (_ensure_wav in zia/zia_service.py)
3. Kannada-to-English Translation Pipeline (translate_to_english in zia/zia_service.py)
4. English STT Audio Transcription Endpoint (routers/voice.py)
5. Kannada STT Audio Transcription & English Translation Endpoint (routers/voice.py)
6. Graceful 502 Error Fallback & TranscribeResponse Fencing (routers/voice.py)
"""

import pytest
import io
from unittest.mock import AsyncMock, patch, MagicMock
from fastapi.testclient import TestClient

from main import app
from zia.zia_service import (
    _extract_transcript,
    _ensure_wav,
    translate_to_english,
    VoiceError,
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


def test_point1_hallucination_filtering():
    """Point 1: Verify STT transcript extraction filters out silent audio hallucinations."""
    # Valid transcript
    valid_payload = {"data": {"transcript": "Show all open robbery cases"}}
    assert _extract_transcript(valid_payload) == "Show all open robbery cases"

    # Silent audio Whisper/STT hallucinations
    for hallucination in ["thank you", "Thank You.", "you.", "subtitles by"]:
        payload = {"data": {"transcript": hallucination}}
        assert _extract_transcript(payload) == ""


@pytest.mark.anyio
async def test_point2_audio_format_wav_normalization():
    """Point 2: Verify audio format normalization handles WAV audio headers."""
    dummy_wav_header = b"RIFF1234WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00"
    processed = await _ensure_wav(dummy_wav_header)
    assert processed.startswith(b"RIFF")
    assert b"WAVE" in processed[:16]


@pytest.mark.anyio
async def test_point3_kannada_translation_pipeline():
    """Point 3: Verify translate_to_english handles Kannada-to-English translation & pass-through."""
    # English pass-through
    en_text = "Show open theft cases"
    res_en = await translate_to_english(en_text, source_language="en")
    assert res_en == en_text

    # Kannada translation mock
    mock_translated = "How many open cases are at my station?"
    with patch("zia.zia_service.get_http_client") as mock_client:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"translated_text": mock_translated}
        mock_client.return_value.post = AsyncMock(return_value=mock_resp)

        res_kn = await translate_to_english("ನನ್ನ ಠಾಣೆಯಲ್ಲಿ ಎಷ್ಟು ತೆರೆದ ಪ್ರಕರಣಗಳಿವೆ?", source_language="kn")
        assert res_kn == mock_translated


def test_point4_http_stt_english_transcribe_endpoint(auth_token):
    """Point 4: Verify POST /api/voice/transcribe transcribes English audio successfully."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {auth_token}"}

    dummy_audio = b"RIFF1234WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00"
    files = {"audio": ("test.wav", io.BytesIO(dummy_audio), "audio/wav")}
    data = {"language": "en"}

    mock_transcript = "Show all open theft cases"
    with patch("routers.voice.transcribe_audio_grpc", new=AsyncMock(return_value=mock_transcript)):
        response = client.post("/api/voice/transcribe", headers=headers, files=files, data=data)
        assert response.status_code == 200
        res_json = response.json()
        assert res_json["transcript"] == mock_transcript
        assert res_json["translated"] is None


def test_point5_http_stt_kannada_transcribe_and_translate_endpoint(auth_token):
    """Point 5: Verify POST /api/voice/transcribe transcribes Kannada audio and returns English translation."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {auth_token}"}

    dummy_audio = b"RIFF1234WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00"
    files = {"audio": ("test_kn.wav", io.BytesIO(dummy_audio), "audio/wav")}
    data = {"language": "kn"}

    kn_transcript = "ನನ್ನ ಠಾಣೆಯಲ್ಲಿ ಎಷ್ಟು ತೆರೆದ ಪ್ರಕರಣಗಳಿವೆ?"
    en_translation = "How many open cases are at my station?"

    with patch("routers.voice.transcribe_audio_grpc", new=AsyncMock(return_value=(kn_transcript, en_translation))):
        response = client.post("/api/voice/transcribe", headers=headers, files=files, data=data)
        assert response.status_code == 200
        res_json = response.json()
        assert res_json["transcript"] == kn_transcript
        assert res_json["translated"] == en_translation


def test_point6_stt_graceful_502_error_fallback(auth_token):
    """Point 6: Verify STT failures raise clean HTTP 502 allowing frontend UI to degrade gracefully to typing."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {auth_token}"}

    dummy_audio = b"RIFF1234WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00"
    files = {"audio": ("error.wav", io.BytesIO(dummy_audio), "audio/wav")}
    data = {"language": "en"}

    with patch("routers.voice.transcribe_audio_grpc", side_effect=VoiceError("Zia STT connection timeout")):
        response = client.post("/api/voice/transcribe", headers=headers, files=files, data=data)
        assert response.status_code == 502
        res_json = response.json()
        assert "detail" in res_json
        assert "Voice transcription unavailable" in res_json["detail"]
