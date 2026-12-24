from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from backend.extractors.base import (
    ExtractLimits,
    ExtractedDocument,
    CsvRecord,
    ParsedCsv,
    ExtractError,
    UnsupportedFormat,
    InvalidFile,
    FileTooLarge,
    ExtractionLimitExceeded,
    ExtractionFailed,
    ExtractorUnavailable,
)


@pytest.fixture
def limits():
    return ExtractLimits(
        max_bytes=1_000_000,
        max_chars=10_000,
        max_image_pixels=1_000_000,
        max_docx_uncompressed_bytes=1_000_000,
        max_csv_rows=100,
        max_qr_payload_chars=2048,
        max_pdf_pages=10,
        pdf_ocr_dpi=150,
        ocr_language="rus+eng",
        ocr_timeout=10.0,
    )


def test_limits_frozen(limits):
    with pytest.raises(FrozenInstanceError):
        limits.max_bytes = 500


def test_limits_defaults(limits):
    assert limits.tesseract_cmd is None


def test_document_frozen():
    document = ExtractedDocument(
        text="Example",
        format="docx",
    )

    with pytest.raises(FrozenInstanceError):
        document.text = "Changed"


def test_document_defaults():
    document = ExtractedDocument(
        text="Example",
        format="docx",
    )

    assert document.warnings == ()
    assert document.pages is None
    assert document.text_pages is None
    assert document.ocr_pages is None
    assert document.qr_payloads == ()


def test_csv_record_frozen():
    record = CsvRecord(row_number=1)

    with pytest.raises(FrozenInstanceError):
        record.row_number = 2


def test_csv_record_defaults():
    record = CsvRecord(row_number=1)

    assert record.email_text is None
    assert record.features is None


def test_parsed_csv_frozen():
    result = ParsedCsv(
        records=(),
        mode="text",
    )

    with pytest.raises(FrozenInstanceError):
        result.mode = "features"


def test_parsed_csv_defaults():
    result = ParsedCsv(
        records=(),
        mode="text",
    )

    assert result.text_column is None
    assert result.warnings == ()


def test_base_exception():
    assert issubclass(ExtractError, ValueError)


@pytest.mark.parametrize(
    "error_class",
    [
        UnsupportedFormat,
        InvalidFile,
        FileTooLarge,
        ExtractionLimitExceeded,
        ExtractionFailed,
        ExtractorUnavailable,
    ],
)
def test_exception_hierarchy(error_class):
    assert issubclass(error_class, ExtractError)
    assert issubclass(error_class, ValueError)

    error = error_class("Тестовая ошибка")

    assert str(error) == "Тестовая ошибка"