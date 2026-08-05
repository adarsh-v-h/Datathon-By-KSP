import os
from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

_this_file = os.path.abspath(__file__)
_config_dir = os.path.dirname(_this_file)      # backend/config
_backend_dir = os.path.dirname(_config_dir)    # backend
_project_root = os.path.dirname(_backend_dir)  # project root
dotenv_path = os.path.join(_project_root, ".env")
load_dotenv(dotenv_path)


class AppSettings(BaseSettings):
    """
    Rust-accelerated settings model using pydantic-core for zero-copy
    environment parsing and validation.
    """
    NOSQL_SESSIONS_TABLE: str = "50009000000120030"
    NOSQL_TRANSCRIPTS_TABLE: str = "50009000000120032"
    CACHE_SEGMENT_SECURITY: str = "50009000000120036"
    CACHE_SEGMENT_AI_LIMITS: str = "50009000000120039"
    CACHE_SEGMENT_PRECOMPUTE: str = "50009000000120042"


    model_config = SettingsConfigDict(
        env_file=dotenv_path if os.path.exists(dotenv_path) else None,
        env_file_encoding="utf-8",
        extra="allow",
    )


_settings_instance = None

def get_settings() -> AppSettings:
    global _settings_instance
    if _settings_instance is None:
        _settings_instance = AppSettings()
    return _settings_instance

REQUIRED_VARS = [
    "CATALYST_API_TOKEN", "CATALYST_ORG_ID",
    "QUICKML_LLM_URL", "MODEL_SQL", "MODEL_ANSWER",
    "DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD",
    "NOSQL_BASE_URL",
    "APP_ENV", "APP_SECRET_KEY", "ALLOWED_ORIGINS",
]

def validate_settings():
    missing = []
    for var in REQUIRED_VARS:
        try:
            val = get(var)
        except ValueError:
            val = None
        if not val:
            missing.append(var)
    if missing:
        raise ValueError(
            "STARTUP FAILED — missing required environment variables:\n"
            + "\n".join(f"  - {v}" for v in missing)
        )

def get(key: str) -> str:
    val = os.getenv(key)
    if not val:
        val = getattr(get_settings(), key, None)
    
    if not val and key.startswith("CATALYST_"):
        ksp_key = f"KSP_{key}"
        val = os.getenv(ksp_key) or getattr(get_settings(), ksp_key, None)

    if not val:
        raise ValueError(f"Environment variable {key} is not set.")
    return str(val)

