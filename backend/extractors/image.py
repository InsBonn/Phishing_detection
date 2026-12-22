from __future__ import annotations

import io
import warnings

from backend.extractors.base import (
    ExtractLimits,
    ExtractedDocument,
    InvalidFile,
    FileTooLarge,
    ExtractionLimitExceeded,
    ExtractionFailed,
    ExtractorUnavailable,
)
from backend.extractors.qr import decode_qr_payloads


def extract(
    data: bytes,
    *,
    limits: ExtractLimits,
) -> ExtractedDocument:
    if len(data) > limits.max_bytes:
        raise FileTooLarge("Размер изображения превышает лимит.")

    try:
        from PIL import Image, ImageOps, UnidentifiedImageError
    except ImportError as exc:
        raise ExtractorUnavailable(
            "Библиотека Pillow недоступна."
        ) from exc

    try:
        with warnings.catch_warnings():
            warnings.simplefilter(
                "error",
                Image.DecompressionBombWarning,
            )

            with Image.open(io.BytesIO(data)) as source:
                formats = {
                    "PNG": "png",
                    "JPEG": "jpg",
                }

                image_format = formats.get(source.format)

                if image_format is None:
                    raise InvalidFile(
                        "Поддерживаются только PNG и JPEG."
                    )

                width, height = source.size

                if width * height > limits.max_image_pixels:
                    raise ExtractionLimitExceeded(
                        "Количество пикселей превышает лимит."
                    )

                source.load()

                image = ImageOps.exif_transpose(source)
                image = image.convert("L")

    except (InvalidFile, ExtractionLimitExceeded):
        raise

    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise ExtractionLimitExceeded(
            "Количество пикселей превышает лимит."
        ) from exc

    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise InvalidFile(
            "Изображение повреждено или имеет неверный формат."
        ) from exc

    from backend import pdf_parser

    try:
        ocr_text = pdf_parser.ocr_image(
            image,
            language=limits.ocr_language,
            timeout=limits.ocr_timeout,
            tesseract_cmd=limits.tesseract_cmd,
        )

    except pdf_parser.OcrUnavailable as exc:
        raise ExtractorUnavailable(
            "Система распознавания текста недоступна."
        ) from exc

    except pdf_parser.OcrFailed as exc:
        raise ExtractionFailed(
            "Не удалось распознать текст изображения."
        ) from exc

    except Exception as exc:
        raise ExtractionFailed(
            "Ошибка при распознавании изображения."
        ) from exc

    qr_payloads, qr_warnings = decode_qr_payloads(
        image,
        limits=limits,
    )

    text = ocr_text.strip()
    result_warnings = list(qr_warnings)

    for payload in qr_payloads:
        if payload not in text:
            text = "\n".join(
                part for part in (text, payload) if part
            )

    if len(text) > limits.max_chars:
        raise FileTooLarge(
            "Текст изображения превышает лимит."
        )

    if not text.strip():
        result_warnings.append(
            "После распознавания изображения текст оказался пустым."
        )

    return ExtractedDocument(
        text=text,
        format=image_format,
        warnings=tuple(result_warnings),
        pages=1,
        text_pages=0,
        ocr_pages=1,
        qr_payloads=qr_payloads,
    )