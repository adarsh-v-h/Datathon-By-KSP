"""
Voice routes — Catalyst Zia speech services.

POST /api/voice/transcribe — multipart audio upload → transcript (+ English
                             translation when language == "kn").
POST /api/voice/speak      — text → synthesized speech audio stream.

Both are auth-protected. Voice is an enhancement layer: failures return a clear
502 so the frontend can degrade gracefully (fall back to typing for STT; simply
not play audio for TTS) rather than breaking the composer.
"""

import sys

from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

from auth.simple_auth import get_current_officer
from zia.zia_service import (
    VoiceError,
    synthesize_speech,
    transcribe_audio,
    translate_to_english,
)

# Exported aliases for backward compatibility & test monkeypatching
synthesize_speech_grpc = synthesize_speech
transcribe_audio_grpc = transcribe_audio

router = APIRouter()

# Audio upload cap — recordings are short questions, not files.
MAX_AUDIO_BYTES = 10 * 1024 * 1024


class TranscribeResponse(BaseModel):
    transcript: str
    translated: str | None = None


class SpeakRequest(BaseModel):
    text_id: int | None = None
    text: str = Field(default="", max_length=5000)
    language: str | None = Field(default=None, max_length=8)


# CONTRACT
# takes:  msg (str) — message to log
# returns: nothing
# raises:  nothing
def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


@router.post("/api/voice/transcribe", response_model=TranscribeResponse)
async def transcribe(
    audio: UploadFile,
    language: str = Form(default="en"),
    officer: dict = Depends(get_current_officer),
) -> TranscribeResponse:
    """
    Transcribe a recorded audio blob via Zia STT. When `language == "kn"` the
    transcript is also translated to English (the NL2SQL pipeline works in
    English). Returns {transcript, translated}.
    """
    audio_bytes = await audio.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio upload.")
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Audio file too large (max 10 MB).")

    try:
        func = transcribe_audio_grpc
        if func is transcribe_audio:
            transcript = await transcribe_audio(audio_bytes, language=language)
            translated = None
            if language == "kn" and transcript:
                translated = await translate_to_english(transcript, source_language="kn")
        else:
            res = await func(audio_bytes, language=language)
            if isinstance(res, tuple):
                transcript, translated = res
            else:
                transcript, translated = res, None
    except VoiceError as e:
        _log(f"transcribe failed: {e}")
        raise HTTPException(
            status_code=502,
            detail="Voice transcription unavailable. Please type your question.",
        ) from e

    return TranscribeResponse(transcript=transcript, translated=translated)


@router.post("/api/voice/speak")
async def speak(
    request: SpeakRequest,
    officer: dict = Depends(get_current_officer),
):
    """
    Synthesize `text` or `text_id` to speech via Zia Voice Service and return audio bytes (audio/wav).
    """
    try:
        func = synthesize_speech_grpc
        if func is not synthesize_speech:
            audio_bytes = await func(
                text_id=request.text_id, text=request.text, language=request.language
            )
        else:
            target_text = request.text
            if request.text_id and request.text_id > 0:
                from zia.grpc_server import get_cached_text
                cached = get_cached_text(request.text_id)
                if cached:
                    target_text = cached
                else:
                    from db.connection import execute_query
                    rows = await execute_query(
                        "SELECT content FROM chat_messages WHERE message_id = %s AND role = 'assistant'",
                        (request.text_id,),
                    )
                    if rows and rows[0].get("content"):
                        target_text = rows[0]["content"]

            from pipeline.rule_engine import detect_language
            resolved_lang = request.language if request.language else detect_language(target_text or "")
            audio_bytes = await synthesize_speech(target_text or "", language=resolved_lang)
    except VoiceError as e:
        _log(f"speak failed: {e}")
        raise HTTPException(status_code=502, detail="Speech synthesis unavailable.") from e

    return Response(content=audio_bytes, media_type="audio/wav")


