"""Определение формата файла и ленивый вызов извлекателей."""

from __future__ import annotations

import importlib
import io
import zipfile
from types import ModuleType
from typing import Any

from backend.extractors.base import (
    CsvMode,
    ExtractedDocument,
    ExtractionFailed,
    ExtractLimits,
    ExtractorUnavailable,
    ParsedCsv,
    UnsupportedFormat,
)

_PDF_MAGIC = b"%PDF-"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"
_ZIP_MAGIC = b"PK\x03\x04"
_DOCX_MAIN_PART = "word/document.xml"

_DOCUMENT_MODULES: dict[str, tuple[str, str]] = {
    "pdf": ("backend.extractors.pdf", "extract"),
    "docx": ("backend.extractors.docx", "extract"),
    "png": ("backend.extractors.image", "extract"),
    "jpg": ("backend.extractors.image", "extract"),
}


def detect_format(
    data: bytes | bytearray | memoryview,
    filename: str | None = None,
) -> str | None:
    """Определяет формат файла по сигнатуре и имени.

    Возвращает ``"pdf"``, ``"png"``, ``"jpg"``, ``"docx"``, ``"csv"`` или
    ``None``. Тип аргумента ``data`` проверяется строго.
    """

    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("данные должны быть bytes, bytearray или memoryview")

    prefix = bytes(data[:1024]).lstrip()
    if prefix.startswith(_PDF_MAGIC):
        return "pdf"

    head = bytes(data[:8])
    if head.startswith(_PNG_MAGIC):
        return "png"
    if head.startswith(_JPEG_MAGIC):
        return "jpg"

    if bytes(data[:4]) == _ZIP_MAGIC:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = archive.namelist()
        except (zipfile.BadZipFile, OSError):
            names = []
        if _DOCX_MAIN_PART in names:
            return "docx"

    if filename and filename.lower().endswith(".csv"):
        return "csv"
    return None


def _load_callable(
    module_name: str,
    attr_name: str,
    *,
    target: str,
) -> Any:
    """Лениво импортирует модуль и возвращает вызываемый атрибут."""
    try:
        module: ModuleType = importlib.import_module(module_name)
    except ImportError as exc:
        raise ExtractorUnavailable(
            f"Извлекатель «{target}» недоступен: не удалось импортировать "
            f"{module_name} ({exc})."
        ) from exc
    try:
        func = getattr(module, attr_name)
    except AttributeError as exc:
        raise ExtractorUnavailable(
            f"Извлекатель «{target}» недоступен: в модуле {module_name} "
            f"нет атрибута {attr_name}."
        ) from exc
    if not callable(func):
        raise ExtractorUnavailable(
            f"Извлекатель «{target}» недоступен: атрибут {module_name}.{attr_name} "
            "не является вызываемым."
        )
    return func


def extract_document(
    data: bytes,
    format_name: str,
    *,
    limits: ExtractLimits,
) -> ExtractedDocument:
    """Извлекает документ указанного формата через ленивый импорт модуля."""
    route = _DOCUMENT_MODULES.get(format_name) if isinstance(format_name, str) else None
    if route is None:
        raise UnsupportedFormat(f"Формат файла «{format_name}» не поддерживается.")
    module_name, attr_name = route
    extractor = _load_callable(module_name, attr_name, target=format_name)
    result = extractor(data, limits=limits)
    if not isinstance(result, ExtractedDocument):
        raise ExtractionFailed(
            f"Извлекатель «{format_name}» вернул неожиданный тип результата: "
            f"{type(result).__name__}."
        )
    return result


def parse_csv(
    data: bytes,
    *,
    mode: CsvMode,
    text_column: str | None = None,
    limits: ExtractLimits,
) -> ParsedCsv:
    """Разбирает CSV через ленивый импорт ``backend.extractors.csv``."""
    parser = _load_callable("backend.extractors.csv", "parse_csv", target="csv")
    result = parser(data, limits=limits, mode=mode, text_column=text_column)
    if not isinstance(result, ParsedCsv):
        raise ExtractionFailed(
            "Извлекатель «csv» вернул неожиданный тип результата: "
            f"{type(result).__name__}."
        )
    return result
