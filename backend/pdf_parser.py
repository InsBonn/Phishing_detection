"""Извлечение текста из PDF: текстовый слой или OCR для сканированных страниц."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

PDF_MAGIC = b"%PDF-"
# Страница с меньшим количеством символов считается сканом и уходит в OCR.
MIN_TEXT_CHARS_PER_PAGE = 20
_INLINE_SPACE_RE = re.compile(r"[ \t\f\v]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")
# PDFium не потокобезопасен, поэтому разбор документов сериализуется.
_PDFIUM_LOCK = threading.Lock()


class PdfError(ValueError):
    """PDF не удалось разобрать или обработать."""


class InvalidPdf(PdfError):
    """Файл не является PDF, повреждён или защищён паролем."""


class PdfPagesLimit(PdfError):
    """В документе больше страниц, чем разрешено настройками."""


class PdfTextLimit(PdfError):
    """Распознанный текст превышает лимит символов."""


class PdfSupportUnavailable(RuntimeError):
    """Библиотека для работы с PDF не установлена на сервере."""


class OcrUnavailable(RuntimeError):
    """OCR-движок недоступен: нет pytesseract или бинарника tesseract."""


class OcrFailed(PdfError):
    """OCR не смог обработать страницу."""


@dataclass(frozen=True)
class PdfText:
    """Распознанный текст документа и статистика по страницам."""

    text: str
    pages: int
    text_pages: int
    ocr_pages: int


def looks_like_pdf(data: bytes) -> bool:
    """Проверяет сигнатуру PDF в начале файла."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        return False
    return bytes(data[:1024]).lstrip().startswith(PDF_MAGIC)


def extract_text(
    data: bytes,
    *,
    max_pages: int,
    max_chars: int,
    dpi: int = 200,
    force_ocr: bool = False,
    language: str = "eng+rus",
    timeout: float = 60.0,
    min_text_chars: int = MIN_TEXT_CHARS_PER_PAGE,
    tesseract_cmd: str | None = None,
) -> PdfText:
    """Возвращает текст PDF, распознавая OCR только страницы без текста.

    Страницы с текстовым слоем (цифровые PDF) читаются напрямую, страницы без
    текста или с очень коротким слоем рендерятся в изображение и распознаются
    OCR. При ``force_ocr`` OCR применяется ко всем страницам.
    """

    if not looks_like_pdf(data):
        raise InvalidPdf("файл не является PDF: отсутствует сигнатура %PDF-")

    pdfium = _load_pdfium()
    with _PDFIUM_LOCK:
        return _extract_text(
            pdfium,
            bytes(data),
            max_pages=max_pages,
            max_chars=max_chars,
            dpi=dpi,
            force_ocr=force_ocr,
            language=language,
            timeout=timeout,
            min_text_chars=min_text_chars,
            tesseract_cmd=tesseract_cmd,
        )


def ocr_image(
    image: Any,
    *,
    language: str = "eng+rus",
    timeout: float = 60.0,
    tesseract_cmd: str | None = None,
) -> str:
    """Распознаёт текст на изображении через Tesseract."""

    try:
        import pytesseract
    except Exception as exc:  # ImportError и ошибки окружения
        raise OcrUnavailable("модуль pytesseract не установлен") from exc

    if tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

    effective_language = _effective_language(language, tesseract_cmd)
    try:
        return pytesseract.image_to_string(
            image,
            lang=effective_language,
            config="--oem 1 --psm 3",
            timeout=timeout,
        )
    except pytesseract.TesseractNotFoundError as exc:
        raise OcrUnavailable(
            "бинарник tesseract не найден; установите tesseract-ocr "
            "и языковые пакеты (например, tesseract-ocr-eng и tesseract-ocr-rus)"
        ) from exc
    except pytesseract.TesseractError as exc:
        raise OcrFailed(f"OCR завершился ошибкой: {exc}") from exc
    except RuntimeError as exc:  # таймаут pytesseract
        raise OcrFailed(f"OCR не уложился в {timeout:g} с: {exc}") from exc


def _extract_text(
    pdfium: Any,
    data: bytes,
    *,
    max_pages: int,
    max_chars: int,
    dpi: int,
    force_ocr: bool,
    language: str,
    timeout: float,
    min_text_chars: int,
    tesseract_cmd: str | None,
) -> PdfText:
    """Разбирает документ под общим локом PDFium."""
    try:
        document = pdfium.PdfDocument(data)
    except Exception as exc:
        raise InvalidPdf(
            "не удалось открыть PDF (возможно, файл повреждён или защищён паролем): "
            f"{exc}"
        ) from exc

    try:
        try:
            pages_total = len(document)
        except Exception as exc:
            raise InvalidPdf(f"не удалось прочитать PDF: {exc}") from exc
        if pages_total == 0:
            raise InvalidPdf("PDF не содержит страниц")
        if pages_total > max_pages:
            raise PdfPagesLimit(
                f"в PDF {pages_total} страниц, допустимо не больше {max_pages}"
            )

        chunks: list[str] = []
        text_pages = 0
        ocr_pages = 0
        total_chars = 0

        for index in range(pages_total):
            try:
                page = document[index]
            except Exception as exc:
                raise InvalidPdf(
                    f"не удалось открыть страницу {index + 1}: {exc}"
                ) from exc
            try:
                page_text = "" if force_ocr else _page_text(page)
                if len(page_text.strip()) >= min_text_chars:
                    text_pages += 1
                else:
                    page_text = _ocr_page(
                        page,
                        dpi=dpi,
                        language=language,
                        timeout=timeout,
                        tesseract_cmd=tesseract_cmd,
                    )
                    ocr_pages += 1
            finally:
                _close_quietly(page)

            cleaned = _normalize(page_text)
            if not cleaned:
                continue
            total_chars += len(cleaned)
            if total_chars > max_chars:
                raise PdfTextLimit(f"текст PDF длиннее {max_chars} символов")
            chunks.append(cleaned)

        return PdfText(
            text="\n\n".join(chunks),
            pages=pages_total,
            text_pages=text_pages,
            ocr_pages=ocr_pages,
        )
    finally:
        _close_quietly(document)


def _load_pdfium() -> Any:
    """Импортирует pypdfium2 лениво, чтобы сервис жил и без PDF-зависимостей."""
    try:
        import pypdfium2
    except Exception as exc:
        raise PdfSupportUnavailable("модуль pypdfium2 не установлен") from exc
    return pypdfium2


def _page_text(page: Any) -> str:
    """Возвращает текст текстового слоя страницы, если он есть."""
    try:
        textpage = page.get_textpage()
    except Exception:
        return ""
    try:
        get_bounded = getattr(textpage, "get_text_bounded", None)
        if callable(get_bounded):
            return get_bounded() or ""
        return textpage.get_text_range() or ""
    except Exception:
        return ""
    finally:
        _close_quietly(textpage)


def _ocr_page(
    page: Any,
    *,
    dpi: int,
    language: str,
    timeout: float,
    tesseract_cmd: str | None,
) -> str:
    """Рендерит страницу в изображение и распознаёт его OCR."""
    scale = max(dpi, 72) / 72.0
    try:
        bitmap = page.render(scale=scale)
    except Exception as exc:
        raise OcrFailed(f"не удалось отрендерить страницу: {exc}") from exc
    try:
        try:
            image = bitmap.to_pil().convert("L")
        except Exception as exc:
            raise OcrFailed(
                f"не удалось получить изображение страницы: {exc}"
            ) from exc
    finally:
        _close_quietly(bitmap)
    return ocr_image(
        image,
        language=language,
        timeout=timeout,
        tesseract_cmd=tesseract_cmd,
    )


@lru_cache(maxsize=32)
def _effective_language(requested: str, tesseract_cmd: str | None) -> str:
    """Оставляет из запрошенных языков только установленные в системе.

    Результат кешируется: список языков Tesseract не меняется во время работы
    процесса, а вызов ``tesseract --list-langs`` стоит отдельных миллисекунд.
    """
    requested_languages = [
        part for part in requested.replace(",", "+").split("+") if part
    ]
    if not requested_languages:
        return "eng"
    try:
        import pytesseract
    except Exception:
        return "+".join(requested_languages)
    if tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    try:
        installed = set(pytesseract.get_languages(config=""))
    except Exception:
        return "+".join(requested_languages)
    available = [name for name in requested_languages if name in installed]
    if available:
        return "+".join(available)
    if "eng" in installed:
        return "eng"
    return "+".join(requested_languages)


def _close_quietly(target: Any) -> None:
    """Закрывает объект PDFium, не мешая пробросу исходной ошибки."""
    close = getattr(target, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


def _normalize(text: str) -> str:
    """Нормализует переводы строк, пробелы и пустые строки."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    normalized = "\n".join(
        _INLINE_SPACE_RE.sub(" ", line).strip() for line in normalized.split("\n")
    )
    normalized = _BLANK_LINES_RE.sub("\n\n", normalized)
    return normalized.strip()
