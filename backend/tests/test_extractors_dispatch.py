from __future__ import annotations

import io
import sys
import zipfile
import subprocess
from types import SimpleNamespace

import pytest

from backend.extractors import dispatch
from backend.extractors.base import (
    ExtractLimits,
    ExtractedDocument,
    ParsedCsv,
    UnsupportedFormat,
    ExtractorUnavailable,
    ExtractionFailed,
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


def make_zip(filename):
    buffer = io.BytesIO()

    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(filename, "test")

    return buffer.getvalue()


@pytest.mark.parametrize(
    "data, filename, expected",
    [
        (b"%PDF-1.7", None, "pdf"),
        (b" \n\r%PDF-1.7", None, "pdf"),
        (b"\x89PNG\r\n\x1a\n", None, "png"),
        (b"\xff\xd8\xff", None, "jpg"),
        (make_zip("word/document.xml"), None, "docx"),
        (make_zip("test.txt"), None, None),
        (make_zip("word/document.xml")[:-20], None, None),
        (b"PK\x03\x04invalid", None, None),
        (b"a,b", "report.CSV", "csv"),
        (b"a,b", "report.xlsx", None),
        (bytearray(b"%PDF-1.7"), None, "pdf"),
        (memoryview(b"%PDF-1.7"), None, "pdf"),
    ],
)
def test_detect_format(data, filename, expected):
    assert dispatch.detect_format(data, filename) == expected


def test_invalid_data_type():
    with pytest.raises(TypeError):
        dispatch.detect_format("test")


def test_unsupported_format(limits):
    with pytest.raises(UnsupportedFormat):
        dispatch.extract_document(
            b"test", "unknown", limits=limits
        )


def test_missing_document_module(monkeypatch, limits):
    monkeypatch.setitem(
        sys.modules, "backend.extractors.docx", None
    )

    with pytest.raises(ExtractorUnavailable):
        dispatch.extract_document(
            b"test", "docx", limits=limits
        )


def test_missing_extract_function(monkeypatch, limits):
    monkeypatch.setitem(
        sys.modules,
        "backend.extractors.docx",
        SimpleNamespace(),
    )

    with pytest.raises(ExtractorUnavailable):
        dispatch.extract_document(
            b"test", "docx", limits=limits
        )


def test_invalid_document_result(monkeypatch, limits):
    monkeypatch.setitem(
        sys.modules,
        "backend.extractors.docx",
        SimpleNamespace(extract=lambda *args, **kwargs: {}),
    )

    with pytest.raises(ExtractionFailed):
        dispatch.extract_document(
            b"test", "docx", limits=limits
        )


@pytest.mark.parametrize(
    "format_name, module_name",
    [
        ("pdf", "backend.extractors.pdf"),
        ("docx", "backend.extractors.docx"),
        ("png", "backend.extractors.image"),
        ("jpg", "backend.extractors.image"),
    ],
)
def test_document_dispatch(
    monkeypatch, limits, format_name, module_name
):
    expected = ExtractedDocument(
        text="test",
        format=format_name,
    )

    def extract(data, **kwargs):
        assert data == b"test"
        assert kwargs["limits"] is limits
        return expected

    monkeypatch.setitem(
        sys.modules,
        module_name,
        SimpleNamespace(extract=extract),
    )

    result = dispatch.extract_document(
        b"test", format_name, limits=limits
    )

    assert result is expected


def test_missing_csv_module(monkeypatch, limits):
    monkeypatch.setitem(
        sys.modules, "backend.extractors.csv", None
    )

    with pytest.raises(ExtractorUnavailable):
        dispatch.parse_csv(
            b"test", mode="text", limits=limits
        )


def test_invalid_csv_result(monkeypatch, limits):
    monkeypatch.setitem(
        sys.modules,
        "backend.extractors.csv",
        SimpleNamespace(
            parse_csv=lambda *args, **kwargs: {}
        ),
    )

    with pytest.raises(ExtractionFailed):
        dispatch.parse_csv(
            b"test", mode="text", limits=limits
        )


def test_csv_dispatch(monkeypatch, limits):
    expected = ParsedCsv(
        records=(),
        mode="text",
        text_column="email_text",
    )

    def parse_csv(data, **kwargs):
        assert data == b"test"
        assert kwargs["limits"] is limits
        assert kwargs["mode"] == "text"
        assert kwargs["text_column"] == "email_text"
        return expected

    monkeypatch.setitem(
        sys.modules,
        "backend.extractors.csv",
        SimpleNamespace(parse_csv=parse_csv),
    )

    result = dispatch.parse_csv(
        b"test",
        mode="text",
        text_column="email_text",
        limits=limits,
    )

    assert result is expected


def test_lazy_import():
    code = (
        "import sys; "
        "import backend.extractors; "
        "assert 'backend.extractors.docx' not in sys.modules; "
        "assert 'backend.extractors.image' not in sys.modules; "
        "assert 'backend.extractors.csv' not in sys.modules"
    )

    subprocess.run(
        [sys.executable, "-c", code],
        check=True,
    )