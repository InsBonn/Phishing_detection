"""Общий контракт извлекателей документов и CSV."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

CsvMode = Literal["text", "features"]


@dataclass(frozen=True)
class ExtractLimits:
    """Лимиты, передаваемые извлекателям файлов."""

    max_bytes: int
    max_chars: int
    max_image_pixels: int
    max_docx_uncompressed_bytes: int
    max_csv_rows: int
    max_qr_payload_chars: int
    max_pdf_pages: int
    pdf_ocr_dpi: int
    ocr_language: str
    ocr_timeout: float
    tesseract_cmd: str | None = None


@dataclass(frozen=True)
class ExtractedDocument:
    """Результат извлечения текста из документа."""

    text: str
    format: str
    warnings: tuple[str, ...] = ()
    pages: int | None = None
    text_pages: int | None = None
    ocr_pages: int | None = None
    qr_payloads: tuple[str, ...] = ()


@dataclass(frozen=True)
class CsvRecord:
    """Одна строка данных CSV в выбранном режиме разбора."""

    row_number: int
    email_text: str | None = None
    features: dict[str, float] | None = None


@dataclass(frozen=True)
class ParsedCsv:
    """Результат разбора CSV-файла."""

    records: tuple[CsvRecord, ...]
    mode: CsvMode
    text_column: str | None = None
    warnings: tuple[str, ...] = ()


class ExtractError(ValueError):
    """Базовая ошибка извлечения данных из файла."""


class UnsupportedFormat(ExtractError):
    """Формат файла не поддерживается извлекателем."""


class InvalidFile(ExtractError):
    """Файл повреждён или не соответствует заявленному формату."""


class FileTooLarge(ExtractError):
    """Размер файла или извлечённого текста превышает лимит."""


class ExtractionLimitExceeded(ExtractError):
    """Извлечение превысило защитный ресурсный лимит."""


class ExtractionFailed(ExtractError):
    """Не удалось извлечь данные из файла."""


class ExtractorUnavailable(ExtractError):
    """Модуль извлекателя или его зависимость недоступны на сервере."""
