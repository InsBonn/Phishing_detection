"""Настройки сервиса PhishNet, считываемые из переменных окружения."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL_PATH = PROJECT_ROOT / "models" / "phishing_model.joblib"

_LOG_LEVELS = frozenset({"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"})


def _env_path(name: str, default: Path) -> Path:
    """Возвращает путь из окружения или значение по умолчанию."""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return Path(raw).expanduser().resolve()


def _env_int(name: str, default: int) -> int:
    """Возвращает целое число из окружения или значение по умолчанию."""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(
            f"Переменная окружения {name} должна быть целым числом, получено: {raw!r}."
        ) from exc


def _env_log_level(name: str, default: str) -> str:
    """Возвращает уровень логирования в верхнем регистре."""
    raw = os.environ.get(name, default).strip().upper()
    if raw not in _LOG_LEVELS:
        allowed = ", ".join(sorted(_LOG_LEVELS))
        raise ValueError(
            f"Переменная окружения {name} содержит недопустимый уровень {raw!r}; "
            f"допустимые значения: {allowed}."
        )
    return raw


@dataclass(frozen=True)
class Settings:
    """Неизменяемые настройки приложения."""

    model_path: Path = DEFAULT_MODEL_PATH
    max_email_chars: int = 200_000
    max_batch_size: int = 500
    top_k: int = 5
    log_level: str = "INFO"

    def __post_init__(self) -> None:
        if self.max_email_chars <= 0:
            raise ValueError("Лимит max_email_chars должен быть положительным.")
        if self.max_batch_size <= 0:
            raise ValueError("Лимит max_batch_size должен быть положительным.")
        if not 1 <= self.top_k <= 20:
            raise ValueError("Значение top_k должно находиться в диапазоне 1..20.")
        if self.log_level not in _LOG_LEVELS:
            allowed = ", ".join(sorted(_LOG_LEVELS))
            raise ValueError(
                f"Недопустимый уровень логирования {self.log_level!r}; "
                f"допустимые значения: {allowed}."
            )

    @classmethod
    def from_env(cls) -> "Settings":
        """Собирает настройки из переменных окружения PHISHNET_*."""
        return cls(
            model_path=_env_path("PHISHNET_MODEL_PATH", DEFAULT_MODEL_PATH),
            max_email_chars=_env_int("PHISHNET_MAX_EMAIL_CHARS", 200_000),
            max_batch_size=_env_int("PHISHNET_MAX_BATCH_SIZE", 500),
            top_k=_env_int("PHISHNET_TOP_K", 5),
            log_level=_env_log_level("PHISHNET_LOG_LEVEL", "INFO"),
        )
