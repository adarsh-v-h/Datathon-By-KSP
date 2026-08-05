import os
import ctypes
import time
import pytest

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_BACKEND_DIR = os.path.dirname(_THIS_DIR)
_SO_PATH = os.path.join(_BACKEND_DIR, "voice", "native_speech_normalizer", "native_speech_normalizer.so")

_lib = ctypes.CDLL(_SO_PATH)
_lib.normalize_for_speech_c.argtypes = [ctypes.c_char_p]
_lib.normalize_for_speech_c.restype = ctypes.c_void_p

_lib.free_speech_normalizer_string_c.argtypes = [ctypes.c_void_p]
_lib.free_speech_normalizer_string_c.restype = None


def test_native_speech_normalizer_abbreviations():
    text = "Report from FIR at WHI and KOR station for officer in BTM."
    ptr = _lib.normalize_for_speech_c(text.encode("utf-8"))
    res = ctypes.string_at(ptr).decode("utf-8")
    _lib.free_speech_normalizer_string_c(ptr)

    assert "F I R" in res
    assert "Whitefield" in res
    assert "Koramangala" in res
    assert "B T M Layout" in res


def test_native_speech_normalizer_numbers():
    text = "In 2026, 47 cases were registered across 5 stations."
    ptr = _lib.normalize_for_speech_c(text.encode("utf-8"))
    res = ctypes.string_at(ptr).decode("utf-8")
    _lib.free_speech_normalizer_string_c(ptr)

    assert "twenty twenty-six" in res
    assert "forty-seven" in res
    assert "five" in res


def test_native_speech_normalizer_benchmark():
    text = "| Station | Count |\n| FIR | 102 |\nSummary: 47 cases reported at WHI station in 2026."
    
    t0 = time.perf_counter()
    for _ in range(50000):
        ptr = _lib.normalize_for_speech_c(text.encode("utf-8"))
        _lib.free_speech_normalizer_string_c(ptr)
    t1 = time.perf_counter()

    elapsed_ms = (t1 - t0) * 1000.0
    print(f"\n[C++20 Speech Normalizer Benchmark] Processed 50,000 text normalizations in {elapsed_ms:.2f} ms")
