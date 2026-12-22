"""Адаптер извлечения текста из PDF поверх ``backend.pdf_parser``."""

from __future__ import annotations

from types import ModuleType

from backend.extractors.base import (
    ExtractedDocument,
    ExtractionFailed,
    ExtractLimits,
    ExtractorUnavailable,
    FileTooLarge,
    InvalidFile,
)


def _load_pdf_parser() -> ModuleType:
    """Лениво импортирует существующий модуль разбора PDF."""
    try:
        from backend import pdf_parser
    except ImportError as exc:
        raise ExtractorUnavailable(
            f"Извлекатель «pdf» недоступен: не удалось импортировать "
            f"backend.pdf_parser ({exc})."
        ) from exc
    return pdf_parser


def extract(data: bytes, *, limits: ExtractLimits) -> ExtractedDocument:
    """Извлекает текст PDF, переводя ошибки pdf_parser в ошибки извлекателей."""
    parser = _load_pdf_parser()
    try:
        extracted = parser.extract_text(
            data,
            max_pages=limits.max_pdf_pages,
            max_chars=limits.max_chars,
            dpi=limits.pdf_ocr_dpi,
            force_ocr=False,
            language=limits.ocr_language,
            timeout=limits.ocr_timeout,
            tesseract_cmd=limits.tesseract_cmd,
        )
    except (parser.OcrUnavailable, parser.PdfSupportUnavailable) as exc:
        raise ExtractorUnavailable(
            f"Извлечение PDF недоступно: {exc}"
        ) from exc
    except parser.PdfTextLimit as exc:
        raise FileTooLarge(f"Текст PDF превышает лимит: {exc}") from exc
    except parser.PdfPagesLimit as exc:
        raise InvalidFile(f"PDF превышает лимит страниц: {exc}") from exc
    except parser.OcrFailed as exc:
        raise ExtractionFailed(f"OCR не смог обработать PDF: {exc}") from exc
    except parser.InvalidPdf as exc:
        raise InvalidFile(f"Некорректный PDF: {exc}") from exc
    except parser.PdfError as exc:
        raise InvalidFile(f"Не удалось разобрать PDF: {exc}") from exc

    warnings: list[str] = []
    if extracted.ocr_pages:
        warnings.append(
            f"Текст распознан OCR на {extracted.ocr_pages} из "
            f"{extracted.pages} страниц."
        )
    if not extracted.text.strip():
        warnings.append("После распознавания PDF текст оказался пустым.")

    return ExtractedDocument(
        text=extracted.text,
        format="pdf",
        warnings=tuple(warnings),
        pages=extracted.pages,
        text_pages=extracted.text_pages,
        ocr_pages=extracted.ocr_pages,
    )
