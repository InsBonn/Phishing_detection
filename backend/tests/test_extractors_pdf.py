from __future__ import annotations

import pytest

from backend import pdf_parser
from backend.extractors import pdf
from backend.extractors.base import (
    ExtractLimits,
    ExtractedDocument,
    ExtractorUnavailable,
    ExtractionFailed,
    FileTooLarge,
    InvalidFile,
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
        tesseract_cmd="test-tesseract",
    )


def test_pdf_parameters(monkeypatch, limits):
    def extract_text(data, **kwargs):
        assert data == b"%PDF-1.7"
        assert kwargs == {
            "max_pages": limits.max_pdf_pages,
            "max_chars": limits.max_chars,
            "dpi": limits.pdf_ocr_dpi,
            "force_ocr": False,
            "language": limits.ocr_language,
            "timeout": limits.ocr_timeout,
            "tesseract_cmd": limits.tesseract_cmd,
        }

        return pdf_parser.PdfText(
            text="Sample PDF text",
            pages=1,
            text_pages=1,
            ocr_pages=0,
        )

    monkeypatch.setattr(
        pdf_parser, "extract_text", extract_text
    )

    result = pdf.extract(b"%PDF-1.7", limits=limits)

    assert isinstance(result, ExtractedDocument)
    assert result.text == "Sample PDF text"


@pytest.mark.parametrize(
    "source_error, expected_error",
    [
        (pdf_parser.OcrUnavailable, ExtractorUnavailable),
        (pdf_parser.PdfSupportUnavailable, ExtractorUnavailable),
        (pdf_parser.PdfTextLimit, FileTooLarge),
        (pdf_parser.PdfPagesLimit, InvalidFile),
        (pdf_parser.OcrFailed, ExtractionFailed),
        (pdf_parser.InvalidPdf, InvalidFile),
        (pdf_parser.PdfError, InvalidFile),
    ],
)
def test_pdf_error_mapping(
    monkeypatch, limits, source_error, expected_error
):
    def extract_text(*args, **kwargs):
        raise source_error("Тестовая ошибка")

    monkeypatch.setattr(
        pdf_parser, "extract_text", extract_text
    )

    with pytest.raises(expected_error):
        pdf.extract(b"%PDF-1.7", limits=limits)


def test_pdf_metadata(monkeypatch, limits):
    monkeypatch.setattr(
        pdf_parser,
        "extract_text",
        lambda *args, **kwargs: pdf_parser.PdfText(
            text="Sample text",
            pages=3,
            text_pages=2,
            ocr_pages=1,
        ),
    )

    result = pdf.extract(b"%PDF-1.7", limits=limits)

    assert result.format == "pdf"
    assert result.pages == 3
    assert result.text_pages == 2
    assert result.ocr_pages == 1
    assert result.qr_payloads == ()


def test_pdf_ocr_warning(monkeypatch, limits):
    monkeypatch.setattr(
        pdf_parser,
        "extract_text",
        lambda *args, **kwargs: pdf_parser.PdfText(
            text="Recognized text",
            pages=2,
            text_pages=1,
            ocr_pages=1,
        ),
    )

    result = pdf.extract(b"%PDF-1.7", limits=limits)

    assert len(result.warnings) == 1
    assert "OCR" in result.warnings[0]
    assert "1" in result.warnings[0]
    assert "2" in result.warnings[0]


@pytest.mark.parametrize("text", ["", " ", "\n\t"])
def test_empty_pdf_warning(monkeypatch, limits, text):
    monkeypatch.setattr(
        pdf_parser,
        "extract_text",
        lambda *args, **kwargs: pdf_parser.PdfText(
            text=text,
            pages=1,
            text_pages=1,
            ocr_pages=0,
        ),
    )

    result = pdf.extract(b"%PDF-1.7", limits=limits)

    assert result.text == text
    assert len(result.warnings) == 1


def test_pdf_without_warnings(monkeypatch, limits):
    monkeypatch.setattr(
        pdf_parser,
        "extract_text",
        lambda *args, **kwargs: pdf_parser.PdfText(
            text="Normal PDF text",
            pages=1,
            text_pages=1,
            ocr_pages=0,
        ),
    )

    result = pdf.extract(b"%PDF-1.7", limits=limits)

    assert result.warnings == ()


def test_empty_ocr_pdf_warnings(monkeypatch, limits):
    monkeypatch.setattr(
        pdf_parser,
        "extract_text",
        lambda *args, **kwargs: pdf_parser.PdfText(
            text="",
            pages=1,
            text_pages=0,
            ocr_pages=1,
        ),
    )

    result = pdf.extract(b"%PDF-1.7", limits=limits)

    assert len(result.warnings) == 2