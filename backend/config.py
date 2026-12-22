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


def _env_float(name: str, default: float) -> float:
    """Возвращает число с плавающей точкой из окружения."""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(
            f"Переменная окружения {name} должна быть числом, получено: {raw!r}."
        ) from exc


def _env_bool(name: str, default: bool) -> bool:
    """Возвращает логическое значение из окружения."""
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(
        f"Переменная окружения {name} должна быть true/false, получено: {raw!r}."
    )


@dataclass(frozen=True)
class Settings:
    """Неизменяемые настройки приложения."""

    model_path: Path = DEFAULT_MODEL_PATH
    max_email_chars: int = 200_000
    max_batch_size: int = 500
    top_k: int = 5
    log_level: str = "INFO"
    max_pdf_bytes: int = 10 * 1024 * 1024
    max_pdf_files: int = 10
    max_pdf_pages: int = 20
    pdf_ocr_dpi: int = 200
    ocr_language: str = "eng+rus"
    ocr_timeout: float = 60.0
    force_pdf_ocr: bool = False
    tesseract_cmd: str | None = None
    max_file_bytes: int = 10 * 1024 * 1024
    max_files: int = 10
    max_image_pixels: int = 25_000_000
    max_docx_uncompressed_bytes: int = 50 * 1024 * 1024
    max_csv_rows: int = 500
    max_qr_payload_chars: int = 4096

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
        if self.max_pdf_bytes <= 0:
            raise ValueError("Лимит max_pdf_bytes должен быть положительным.")
        if self.max_pdf_files <= 0:
            raise ValueError("Лимит max_pdf_files должен быть положительным.")
        if self.max_pdf_pages <= 0:
            raise ValueError("Лимит max_pdf_pages должен быть положительным.")
        if not 72 <= self.pdf_ocr_dpi <= 600:
            raise ValueError("Значение pdf_ocr_dpi должно лежать в диапазоне 72..600.")
        if not self.ocr_language.strip():
            raise ValueError("Значение ocr_language не должно быть пустым.")
        if self.ocr_timeout <= 0:
            raise ValueError("Значение ocr_timeout должно быть положительным.")
        if self.max_file_bytes <= 0:
            raise ValueError("Лимит max_file_bytes должен быть положительным.")
        if self.max_files <= 0:
            raise ValueError("Лимит max_files должен быть положительным.")
        if self.max_image_pixels <= 0:
            raise ValueError("Лимит max_image_pixels должен быть положительным.")
        if self.max_docx_uncompressed_bytes <= 0:
            raise ValueError(
                "Лимит max_docx_uncompressed_bytes должен быть положительным."
            )
        if self.max_csv_rows <= 0:
            raise ValueError("Лимит max_csv_rows должен быть положительным.")
        if self.max_qr_payload_chars <= 0:
            raise ValueError("Лимит max_qr_payload_chars должен быть положительным.")

    @classmethod
    def from_env(cls) -> "Settings":
        """Собирает настройки из переменных окружения PHISHNET_*."""
        return cls(
            model_path=_env_path("PHISHNET_MODEL_PATH", DEFAULT_MODEL_PATH),
            max_email_chars=_env_int("PHISHNET_MAX_EMAIL_CHARS", 200_000),
            max_batch_size=_env_int("PHISHNET_MAX_BATCH_SIZE", 500),
            top_k=_env_int("PHISHNET_TOP_K", 5),
            log_level=_env_log_level("PHISHNET_LOG_LEVEL", "INFO"),
            max_pdf_bytes=_env_int("PHISHNET_MAX_PDF_BYTES", 10 * 1024 * 1024),
            max_pdf_files=_env_int("PHISHNET_MAX_PDF_FILES", 10),
            max_pdf_pages=_env_int("PHISHNET_MAX_PDF_PAGES", 20),
            pdf_ocr_dpi=_env_int("PHISHNET_PDF_DPI", 200),
            ocr_language=os.environ.get("PHISHNET_OCR_LANG", "eng+rus"),
            ocr_timeout=_env_float("PHISHNET_OCR_TIMEOUT", 60.0),
            force_pdf_ocr=_env_bool("PHISHNET_PDF_FORCE_OCR", False),
            tesseract_cmd=os.environ.get("PHISHNET_TESSERACT_CMD") or None,
            max_file_bytes=_env_int(
                "PHISHNET_MAX_FILE_BYTES", 10 * 1024 * 1024
            ),
            max_files=_env_int("PHISHNET_MAX_FILES", 10),
            max_image_pixels=_env_int(
                "PHISHNET_MAX_IMAGE_PIXELS", 25_000_000
            ),
            max_docx_uncompressed_bytes=_env_int(
                "PHISHNET_MAX_DOCX_UNCOMPRESSED_BYTES", 50 * 1024 * 1024
            ),
            max_csv_rows=_env_int("PHISHNET_MAX_CSV_ROWS", 500),
            max_qr_payload_chars=_env_int(
                "PHISHNET_MAX_QR_PAYLOAD_CHARS", 4096
            ),
        )
