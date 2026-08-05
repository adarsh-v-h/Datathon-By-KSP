"""
Test suite to validate deployment configuration mapping and ensure no runtime
env variables or secrets are missing from the AppSail deploy generator script.
"""
import os
import json
import pytest
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
_backend_dir = os.path.join(_ROOT, "backend")
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)

from scripts.gen_app_config import _REQUIRED_ENV_VAR_SOURCES, _OPTIONAL_ENV_VAR_SOURCES
_ENV_EXAMPLE_PATH = os.path.join(_ROOT, ".env.example")
_TEMPLATE_PATH = os.path.join(_ROOT, "backend", "app-config.template.json")


def test_app_config_template_exists():
    """Verify that backend/app-config.template.json exists and is valid JSON."""
    assert os.path.exists(_TEMPLATE_PATH), "app-config.template.json is missing!"
    with open(_TEMPLATE_PATH, encoding="utf-8") as f:
        data = json.load(f)
    assert "stack" in data
    assert data["stack"] == "python_3_10"
    assert "command" in data
    assert "env_variables" in data


def test_voice_urls_mapped_in_deploy_generator():
    """Verify that Zia Voice URLs (ZIA_STT_URL, ZIA_TTS_URL, ZIA_TRANSLATE_URL) are mapped."""
    assert "ZIA_STT_URL" in _OPTIONAL_ENV_VAR_SOURCES
    assert "ZIA_TTS_URL" in _OPTIONAL_ENV_VAR_SOURCES
    assert "ZIA_TRANSLATE_URL" in _OPTIONAL_ENV_VAR_SOURCES


def test_env_example_keys_coverage():
    """Ensure all critical keys in .env.example are covered by required or optional mappings."""
    if not os.path.exists(_ENV_EXAMPLE_PATH):
        pytest.skip(".env.example not found")

    mapped_env_keys = set(_REQUIRED_ENV_VAR_SOURCES.values()) | set(_OPTIONAL_ENV_VAR_SOURCES.values())

    with open(_ENV_EXAMPLE_PATH, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key = line.split("=")[0].strip()
            # Allow local overrides or internal flags
            if key in ("PORT", "HOST", "VITE_API_BASE_URL"):
                continue
            assert key in mapped_env_keys, f"Key '{key}' in .env.example is missing from gen_app_config.py mappings!"
