"""
Configuration management for the court chat application.

Loads settings from .env without polluting os.environ.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

from dotenv import dotenv_values


BASE_DIR = Path(__file__).resolve().parent.parent
UPLOADS_DIR = BASE_DIR / "uploads"
PROMPTS_DIR = BASE_DIR / "prompts"
DB_PATH = BASE_DIR / "chat.db"


def _load_local_env() -> Dict[str, str]:
    """Read .env without mutating os.environ."""
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return {}
    data = dotenv_values(env_path)
    out: Dict[str, str] = {}
    for k, v in data.items():
        if isinstance(k, str) and isinstance(v, str):
            out[k] = v
    return out


def _env_bool(env: Dict[str, str], key: str, default: bool) -> bool:
    v = (env.get(key) or "").strip().lower()
    if not v:
        return default
    return v in ("1", "true", "yes", "y", "on")


def _env_int(env: Dict[str, str], key: str, default: int) -> int:
    try:
        return int((env.get(key) or "").strip())
    except Exception:
        return default


@dataclass(frozen=True)
class Config:
    """Application configuration."""

    # Paths
    base_dir: Path
    uploads_dir: Path
    prompts_dir: Path
    db_path: Path

    # History limits
    history_limit_default: int
    history_limit_max: int
    ai_history_limit: int

    # AI test session
    enable_ai_test_session: bool
    default_ai_instruct: str

    # Court judge settings
    court_judge_enabled: bool
    court_judge_use_images: bool
    court_judge_history_rounds: int
    court_judge_max_concurrency: int
    court_end_threshold: int

    # Server settings
    host: str
    port: int


def load_config() -> Config:
    """Load configuration from environment."""
    env = _load_local_env()

    return Config(
        # Paths
        base_dir=BASE_DIR,
        uploads_dir=UPLOADS_DIR,
        prompts_dir=PROMPTS_DIR,
        db_path=DB_PATH,

        # History limits
        history_limit_default=100,
        history_limit_max=500,
        ai_history_limit=30,

        # AI test session
        enable_ai_test_session=False,  # Disabled - AI chat test ended
        default_ai_instruct="你是一个简洁的人工智能助手，为用户提供各种问题的解答。",

        # Court judge settings
        court_judge_enabled=_env_bool(env, "COURT_JUDGE_ENABLED", True),
        court_judge_use_images=_env_bool(env, "COURT_JUDGE_USE_IMAGES", True),
        court_judge_history_rounds=max(0, min(3, _env_int(env, "COURT_JUDGE_HISTORY_ROUNDS", 3))),
        court_judge_max_concurrency=max(1, _env_int(env, "COURT_JUDGE_MAX_CONCURRENCY", 2)),
        court_end_threshold=80,

        # Server settings
        host=env.get("HOST", "0.0.0.0"),
        port=_env_int(env, "PORT", 7004),
    )


# Prompt cache (process lifetime)
_prompt_cache: Dict[str, str] = {}


def read_prompt(filename: str) -> str:
    """Read a prompt file from ./prompts. Cached for process lifetime."""
    if filename in _prompt_cache:
        return _prompt_cache[filename]
    p = PROMPTS_DIR / filename
    try:
        text = p.read_text(encoding="utf-8")
    except Exception:
        text = ""
    _prompt_cache[filename] = text
    return text


# Global config instance
config = load_config()
