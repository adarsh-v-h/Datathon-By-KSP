"""
Zoho Zia Cognitive Services: Speech-to-Text (STT), Text Translation (TTT), Text-to-Speech (TTS).

Auth convention matches every other Catalyst call in this codebase:
`Authorization: Zoho-oauthtoken {token}` plus the `CATALYST-ORG` header.
"""

import sys
import httpx
from config.settings import get
from config.catalyst_token import get_access_token
from http_client import get_http_client
import asyncio

class VoiceError(Exception):
    """Raised when a Zia STT/TTS call fails or returns an unusable response."""
    pass


_TTS_MAX_CHARS = 400


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


async def _zia_headers(extra: dict | None = None) -> dict:
    headers = {
        "Authorization": f"Zoho-oauthtoken {await get_access_token()}",
        "CATALYST-ORG": get("CATALYST_ORG_ID"),
    }
    if extra:
        headers.update(extra)
    return headers


def _unwrap(data: dict) -> dict:
    if isinstance(data, dict) and isinstance(data.get("data"), dict):
        return data["data"]
    return data if isinstance(data, dict) else {}


_STT_HALLUCINATIONS = {"you", "you.", "you!", "thank you", "thank you.", "thanks", "subtitles by", "."}


def _extract_transcript(payload: dict) -> str:
    inner = _unwrap(payload)
    for key in ("transcript", "text", "transcription", "result"):
        val = inner.get(key)
        if isinstance(val, str) and val.strip():
            cleaned = val.strip()
            if cleaned.lower().strip() in _STT_HALLUCINATIONS:
                return ""
            return cleaned
    return ""


def _extract_translation(payload: dict) -> str:
    inner = _unwrap(payload)
    for key in ("translated_text", "translation", "text", "result"):
        val = inner.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


async def _ensure_wav(audio_bytes: bytes) -> bytes:
    if audio_bytes.startswith(b"RIFF") and b"WAVE" in audio_bytes[:16]:
        return audio_bytes
    try:
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-y", "-i", "pipe:0", "-f", "wav", "-ac", "1", "-ar", "16000", "pipe:1",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await proc.communicate(input=audio_bytes)
        if proc.returncode == 0 and stdout.startswith(b"RIFF"):
            return stdout
    except Exception as e:
        _log(f"ffmpeg conversion to wav failed: {e}")
    return audio_bytes


async def transcribe_audio(audio_bytes: bytes, language: str = "en") -> str:
    try:
        url = get("ZIA_STT_URL")
    except ValueError as e:
        raise VoiceError(f"STT not configured: {e}") from e

    wav_bytes = await _ensure_wav(audio_bytes)
    files = {"file": ("audio.wav", wav_bytes, "audio/wav")}
    data = {"language": language}

    try:
        client = get_http_client()
        resp = await client.post(
            url, headers=await _zia_headers(), files=files, data=data, timeout=20.0
        )
    except httpx.HTTPError as e:
        raise VoiceError(f"STT request failed: {e}") from e

    if resp.status_code != 200:
        body = resp.text[:300] if resp.text else "<empty>"
        raise VoiceError(f"STT returned HTTP {resp.status_code}: {body}")

    try:
        payload = resp.json()
    except ValueError as e:
        raise VoiceError(f"STT response was not valid JSON: {e}") from e

    transcript = _extract_transcript(payload)
    if not transcript:
        _log(f"STT returned no transcript; raw response keys: {list(payload.keys()) if isinstance(payload, dict) else type(payload)}")
        raise VoiceError("STT returned an empty transcript.")
    return transcript


async def translate_to_english(text: str, source_language: str = "kn") -> str:
    if not text or not text.strip():
        return text
    if source_language == "en":
        return text

    try:
        url = get("ZIA_TRANSLATE_URL")
    except ValueError as e:
        _log(f"translation not configured, passing text through: {e}")
        return text

    payload = {
        "text": text,
        "src_lang": source_language,
        "tgt_lang": "en",
    }

    try:
        client = get_http_client()
        resp = await client.post(
            url,
            headers=await _zia_headers({"Content-Type": "application/json"}),
            json=payload,
            timeout=10.0,
        )
        if resp.status_code == 200:
            data = resp.json()
            translated = data.get("translated_text")
            if translated:
                return translated
            _log("translation returned empty result; passing original text through")
        else:
            _log(f"translation returned HTTP {resp.status_code}; passing original text through")
    except Exception as e:
        _log(f"translation failed, passing original text through: {e}")

    return text


def _strip_markdown_for_speech(text: str) -> str:
    import re
    text = re.sub(r'\|.*\|', '', text)
    text = re.sub(r'^\s*[-:]+\s*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'[*_#`]', '', text)
    text = re.sub(r'\n{2,}', ' ', text)
    return text.strip()


def _normalize_for_speech(text: str) -> str:
    replacements = {
        r'\bFIR\b': 'F I R',
        r'\bWHI\b': 'Whitefield',
        r'\bKOR\b': 'Koramangala',
        r'\bBTM\b': 'B T M Layout',
        r'\bHSR\b': 'H S R Layout',
        r'\bJPN\b': 'J P Nagar',
        r'\bRAJ\b': 'Rajajinagar',
        r'\bMAL\b': 'Malleshwaram',
        r'\bYES\b': 'Yeshwanthpur',
        r'\bECE\b': 'Electronic City',
        r'\bHEB\b': 'Hebbal',
        r'\bSHI\b': 'Shivajinagar',
    }
    import re
    for pattern, replacement in replacements.items():
        text = re.sub(pattern, replacement, text)
    return text


_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
         "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
         "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _int_to_words(n: int) -> str:
    if n < 0:
        return "minus " + _int_to_words(-n)
    if n < 20:
        return _ONES[n]
    if n < 100:
        tens_part = _TENS[n // 10]
        rem = n % 10
        return f"{tens_part}-{_ONES[rem]}" if rem else tens_part
    if n < 1000:
        hundreds = _ONES[n // 100] + " hundred"
        rem = n % 100
        return f"{hundreds} {_int_to_words(rem)}" if rem else hundreds
    if n < 1000000:
        thousands = _int_to_words(n // 1000) + " thousand"
        rem = n % 1000
        return f"{thousands} {_int_to_words(rem)}" if rem else thousands
    return str(n)


def _number_match_to_natural_words(match) -> str:
    num_str = match.group(0)
    try:
        n = int(num_str)
    except ValueError:
        return num_str

    if 1900 <= n <= 2099:
        if n == 2000:
            return "two thousand"
        if 2001 <= n <= 2009:
            return f"two thousand {_ONES[n - 2000]}"
        first_two = n // 100
        last_two = n % 100
        return f"{_int_to_words(first_two)} {_int_to_words(last_two)}"

    return _int_to_words(n)


def _numbers_to_words(text: str) -> str:
    import re
    return re.sub(r'\b\d+\b', _number_match_to_natural_words, text)


async def synthesize_speech(text: str, language: str = "en") -> bytes:
    raw_text = (text or "").strip()
    if language == "kn" and raw_text:
        raw_text = await translate_to_english(raw_text, source_language="kn")

    clipped = _normalize_for_speech(_numbers_to_words(_strip_markdown_for_speech(raw_text)))[:_TTS_MAX_CHARS]
    if not clipped:
        raise VoiceError("No text to synthesize.")

    try:
        url = get("ZIA_TTS_URL")
    except ValueError as e:
        raise VoiceError(f"TTS not configured: {e}") from e

    payload = {
        "text": clipped,
        "language": "en",
        "speaker": "Mary",
        "pitch": "moderate",
        "speed": "moderate",
        "emotion": "neutral",
    }

    try:
        client = get_http_client()
        resp = await client.post(
            url,
            headers=await _zia_headers({"Content-Type": "application/json"}),
            json=payload,
            timeout=30.0,
        )
        if resp.status_code == 401:
            from config.catalyst_token import invalidate
            invalidate()
            resp = await client.post(
                url,
                headers=await _zia_headers({"Content-Type": "application/json"}),
                json=payload,
                timeout=30.0,
            )
    except httpx.HTTPError as e:
        raise VoiceError(f"TTS request failed: {e}") from e

    if resp.status_code != 200:
        body = resp.text[:300] if resp.text else "<empty>"
        raise VoiceError(f"TTS returned HTTP {resp.status_code}: {body}")

    if not resp.content:
        raise VoiceError("TTS returned empty audio.")
    return resp.content


async def ping_tts() -> None:
    """Ping Zia Speech Synthesis REST endpoint to eliminate cold-start latency."""
    try:
        await synthesize_speech(text="OK", language="en")
    except Exception as e:
        _log(f"TTS warm-up ping failed: {e}")


async def ping_stt() -> None:
    """Ping Zia Speech Recognition REST endpoint to eliminate cold-start latency."""
    try:
        dummy_wav = b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x11\x2b\x00\x00\x11\x2b\x00\x00\x01\x00\x08\x00data\x00\x00\x00\x00"
        await transcribe_audio(dummy_wav, language="en")
    except Exception as e:
        _log(f"STT warm-up ping failed: {e}")


async def ping_ttt() -> None:
    """Ping Zia Translation REST endpoint to eliminate cold-start latency."""
    try:
        await translate_to_english("ನಮಸ್ಕಾರ", source_language="kn")
    except Exception as e:
        _log(f"TTT warm-up ping failed: {e}")


async def ping_zia() -> None:
    """
    Ping all 3 Zia cognitive services (TTS, STT, TTT) simultaneously via HTTP REST API
    on a timed interval to keep endpoints warm continuously.
    """
    await asyncio.gather(
        ping_tts(),
        ping_stt(),
        ping_ttt(),
        return_exceptions=True
    )


# Backward compatibility aliases (Direct REST bindings, zero gRPC overhead)
ping_voice = ping_zia
synthesize_speech_grpc = synthesize_speech

async def transcribe_audio_grpc(audio_bytes: bytes, language: str = "en") -> tuple[str, str | None]:
    transcript = await transcribe_audio(audio_bytes, language=language)
    translated = None
    if language == "kn" and transcript:
        translated = await translate_to_english(transcript, source_language="kn")
    return transcript, translated

translate_text_grpc = translate_to_english

async def close_zia_grpc_client():
    pass

close_voice_grpc_client = close_zia_grpc_client
