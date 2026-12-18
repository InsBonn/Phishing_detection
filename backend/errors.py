"""Доменные ошибки сервиса и их HTTP-статусы."""

from __future__ import annotations


class DomainError(Exception):
    """Базовая ошибка предметной области с HTTP-статусом и машинным кодом."""

    status_code: int = 500
    code: str = "internal_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class InvalidFeatures(DomainError):
    """Набор признаков не соответствует контракту модели."""

    status_code = 422
    code = "invalid_features"


class InvalidRequest(DomainError):
    """Запрос структурно корректен, но нарушает ограничения сервиса."""

    status_code = 422
    code = "invalid_request"


class EmailTooLarge(DomainError):
    """Размер письма превышает разрешённый лимит."""

    status_code = 413
    code = "email_too_large"


class ModelUnavailable(DomainError):
    """Модель не загружена или несовместима с контрактом признаков."""

    status_code = 503
    code = "model_unavailable"


class FeatureExtractionError(DomainError):
    """Не удалось извлечь признаки из текста письма."""

    status_code = 422
    code = "feature_extraction_error"


class FeatureExtractionUnavailable(DomainError):
    """Модуль извлечения признаков недоступен на сервере."""

    status_code = 503
    code = "feature_extraction_unavailable"


class InvalidPdf(DomainError):
    """Файл не является PDF, повреждён, защищён паролем или превышает лимиты."""

    status_code = 422
    code = "invalid_pdf"


class PdfTooLarge(DomainError):
    """PDF или распознанный из него текст превышает лимит."""

    status_code = 413
    code = "pdf_too_large"


class TooManyPdfFiles(DomainError):
    """В запросе больше PDF-файлов, чем разрешено."""

    status_code = 422
    code = "too_many_files"


class PdfUnavailable(DomainError):
    """Поддержка PDF не установлена на сервере."""

    status_code = 503
    code = "pdf_unavailable"


class OcrUnavailable(DomainError):
    """OCR-движок недоступен на сервере."""

    status_code = 503
    code = "ocr_unavailable"


class OcrFailed(DomainError):
    """OCR не смог обработать страницу документа."""

    status_code = 422
    code = "ocr_failed"
