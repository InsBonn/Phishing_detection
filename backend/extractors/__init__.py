"""Пакет извлечения текста и данных из файлов разных форматов."""

from __future__ import annotations

from backend.extractors.base import (
    CsvMode,
    CsvRecord,
    ExtractError,
    ExtractedDocument,
    ExtractionFailed,
    ExtractionLimitExceeded,
    ExtractLimits,
    ExtractorUnavailable,
    FileTooLarge,
    InvalidFile,
    ParsedCsv,
    UnsupportedFormat,
)
from backend.extractors.dispatch import detect_format, extract_document, parse_csv

__all__ = [
    "CsvMode",
    "CsvRecord",
    "ExtractError",
    "ExtractedDocument",
    "ExtractionFailed",
    "ExtractionLimitExceeded",
    "ExtractLimits",
    "ExtractorUnavailable",
    "FileTooLarge",
    "InvalidFile",
    "ParsedCsv",
    "UnsupportedFormat",
    "detect_format",
    "extract_document",
    "parse_csv",
]
