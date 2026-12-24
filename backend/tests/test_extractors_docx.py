from __future__ import annotations

import io
import zipfile
from dataclasses import replace

import pytest

from backend.extractors.base import (
    ExtractLimits,
    ExtractedDocument,
    InvalidFile,
    FileTooLarge,
    ExtractionLimitExceeded,
)
from backend.extractors.docx import extract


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


def make_docx(parts: dict[str, str]) -> bytes:
    buffer = io.BytesIO()

    with zipfile.ZipFile(
        buffer, "w", zipfile.ZIP_DEFLATED
    ) as archive:
        for name, content in parts.items():
            archive.writestr(name, content)

    return buffer.getvalue()


def make_document(body: str) -> str:
    return f"""
    <w:document
        xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
        <w:body>
            {body}
        </w:body>
    </w:document>
    """


def test_paragraphs(limits):
    data = make_docx({
        "word/document.xml": make_document("""
            <w:p><w:r><w:t>Первый абзац</w:t></w:r></w:p>
            <w:p><w:r><w:t>Второй абзац</w:t></w:r></w:p>
        """)
    })

    result = extract(data, limits=limits)

    assert isinstance(result, ExtractedDocument)
    assert result.format == "docx"
    assert result.text == "Первый абзац\nВторой абзац"
    assert result.warnings == ()
    assert result.pages is None
    assert result.text_pages is None
    assert result.ocr_pages is None
    assert result.qr_payloads == ()


def test_table(limits):
    data = make_docx({
        "word/document.xml": make_document("""
            <w:tbl>
                <w:tr>
                    <w:tc><w:p><w:r><w:t>A1</w:t></w:r></w:p></w:tc>
                    <w:tc><w:p><w:r><w:t>B1</w:t></w:r></w:p></w:tc>
                </w:tr>
                <w:tr>
                    <w:tc><w:p><w:r><w:t>A2</w:t></w:r></w:p></w:tc>
                    <w:tc><w:p><w:r><w:t>B2</w:t></w:r></w:p></w:tc>
                </w:tr>
            </w:tbl>
        """)
    })

    result = extract(data, limits=limits)

    assert result.text == "A1\tB1\nA2\tB2"


def test_hyperlink(limits):
    data = make_docx({
        "word/document.xml": make_document("""
            <w:p>
                <w:hyperlink r:id="rId1">
                    <w:r><w:t>Войти</w:t></w:r>
                </w:hyperlink>
            </w:p>
        """),
        "word/_rels/document.xml.rels": """
            <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
                <Relationship
                    Id="rId1"
                    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"
                    Target="https://example.com/login"
                    TargetMode="External"/>
            </Relationships>
        """,
    })

    result = extract(data, limits=limits)

    assert "Войти" in result.text
    assert "https://example.com/login" in result.text


def test_headers_and_footers(limits):
    data = make_docx({
        "word/document.xml": make_document("""
            <w:p><w:r><w:t>Основной текст</w:t></w:r></w:p>
        """),
        "word/header1.xml": """
            <w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
                <w:p><w:r><w:t>Верхний колонтитул</w:t></w:r></w:p>
            </w:hdr>
        """,
        "word/footer1.xml": """
            <w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
                <w:p><w:r><w:t>Нижний колонтитул</w:t></w:r></w:p>
            </w:ftr>
        """,
    })

    result = extract(data, limits=limits)

    assert "Основной текст" in result.text
    assert "Верхний колонтитул" in result.text
    assert "Нижний колонтитул" in result.text


def test_invalid_zip(limits):
    with pytest.raises(InvalidFile):
        extract(b"invalid file", limits=limits)


def test_missing_document(limits):
    data = make_docx({"example.txt": "text"})

    with pytest.raises(InvalidFile):
        extract(data, limits=limits)


def test_invalid_xml(limits):
    data = make_docx({
        "word/document.xml": "<broken"
    })

    with pytest.raises(InvalidFile):
        extract(data, limits=limits)


def test_uncompressed_limit(limits):
    data = make_docx({
        "word/document.xml": make_document("""
            <w:p><w:r><w:t>Текст</w:t></w:r></w:p>
        """),
        "extra.txt": "A" * 10_000,
    })

    small_limits = replace(
        limits,
        max_docx_uncompressed_bytes=1000,
    )

    with pytest.raises(ExtractionLimitExceeded):
        extract(data, limits=small_limits)


def test_bytes_limit(limits):
    data = make_docx({
        "word/document.xml": make_document("")
    })

    small_limits = replace(limits, max_bytes=10)

    with pytest.raises(FileTooLarge):
        extract(data, limits=small_limits)


def test_chars_limit(limits):
    data = make_docx({
        "word/document.xml": make_document("""
            <w:p><w:r><w:t>Длинный текст</w:t></w:r></w:p>
        """)
    })

    small_limits = replace(limits, max_chars=5)

    with pytest.raises(FileTooLarge):
        extract(data, limits=small_limits)


def test_empty_document(limits):
    data = make_docx({
        "word/document.xml": make_document("")
    })

    result = extract(data, limits=limits)

    assert result.text == ""
    assert result.warnings

def test_forbidden_dtd(limits):
    document = '<!DOCTYPE w:document>' + make_document(
        "<w:p><w:r><w:t>Текст</w:t></w:r></w:p>"
    )

    data = make_docx({
        "word/document.xml": document
    })

    with pytest.raises(InvalidFile):
        extract(data, limits=limits)