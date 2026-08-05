"""
Catalyst Zia voice services: speech-to-text, translation, text-to-speech.
Accelerated with compiled C++20 native binary library (native_speech_normalizer.so).
"""

import sys
import os
import ctypes
import httpx

from config.settings import get
from config.catalyst_token import get_access_token
from http_client import get_http_client
import asyncio

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_SO_PATH = os.path.join(_THIS_DIR, "native_speech_normalizer", "native_speech_normalizer.so")

_native_normalizer_lib = None
if os.path.exists(_SO_PATH):
    try:
        _native_normalizer_lib = ctypes.CDLL(_SO_PATH)
        _native_normalizer_lib.normalize_for_speech_c.argtypes = [ctypes.c_char_p]
        _native_normalizer_lib.normalize_for_speech_c.restype = ctypes.c_void_p
        _native_normalizer_lib.free_speech_normalizer_string_c.argtypes = [ctypes.c_void_p]
        _native_normalizer_lib.free_speech_normalizer_string_c.restype = None
    except Exception as e:
        print(f"[FALLBACK] C++ Native Speech Normalizer: Could not load native_speech_normalizer.so ({e}). Falling back to pure Python text normalizer.", file=sys.stderr)
        _native_normalizer_lib = None



class VoiceError(Exception):
    """Raised when a Zia STT/TTS call fails or returns an unusable response."""
    pass


_TTS_MAX_CHARS = 200
_STT_HALLUCINATIONS = {"you", "you.", "you!", "thank you", "thank you.", "thanks", "subtitles by", "."}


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


def normalize_speech_text(text: str) -> str:
    """
    Normalize markdown, station abbreviations, and numbers for TTS.
    Uses C++20 compiled binary (`native_speech_normalizer.so`) for native execution.
    """
    if _native_normalizer_lib:
        ptr = _native_normalizer_lib.normalize_for_speech_c(text.encode("utf-8"))
        if ptr:
            res = ctypes.string_at(ptr).decode("utf-8")
            _native_normalizer_lib.free_speech_normalizer_string_c(ptr)
            return res
    return _normalize_for_speech(_numbers_to_words(_strip_markdown_for_speech(text)))


async def synthesize_speech(text: str, language: str = "en") -> bytes:
    """
    Convert `text` to speech audio via Zia TTS. Returns raw audio bytes.
    """
    raw_text = (text or "").strip()
    if language == "kn" and raw_text:
        raw_text = await translate_to_english(raw_text, source_language="kn")

    clipped = normalize_speech_text(raw_text)[:_TTS_MAX_CHARS]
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
