from __future__ import annotations

import io
import sys
from dataclasses import replace

import pytest
import zxingcpp
from PIL import Image

from backend import pdf_parser
from backend.extractors.base import (
    ExtractLimits,
    ExtractedDocument,
    InvalidFile,
    FileTooLarge,
    ExtractionLimitExceeded,
    ExtractionFailed,
    ExtractorUnavailable,
)
from backend.extractors.image import extract
from backend.extractors.qr import decode_qr_payloads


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


@pytest.fixture
def mock_ocr(monkeypatch):
    def fake_ocr(image, **kwargs):
        assert image.mode == "L"
        return "Тестовый текст"

    monkeypatch.setattr(
        pdf_parser,
        "ocr_image",
        fake_ocr,
    )


def image_bytes(image, format="PNG"):
    buffer = io.BytesIO()
    image.save(buffer, format=format)
    return buffer.getvalue()


def make_image(format="PNG", size=(200, 200)):
    image = Image.new("RGB", size, "white")
    return image_bytes(image, format)


def make_qr(payload):
    barcode = zxingcpp.create_barcode(
        payload,
        zxingcpp.BarcodeFormat.QRCode,
    )

    bitmap = zxingcpp.write_barcode_to_image(
        barcode,
        scale=5,
    )

    return Image.fromarray(bitmap).convert("L")


@pytest.mark.parametrize(
    ("source_format", "expected_format"),
    [
        ("PNG", "png"),
        ("JPEG", "jpg"),
    ],
)
def test_image_formats(
    limits,
    mock_ocr,
    source_format,
    expected_format,
):
    result = extract(
        make_image(source_format),
        limits=limits,
    )

    assert isinstance(result, ExtractedDocument)
    assert result.format == expected_format
    assert result.text == "Тестовый текст"
    assert result.pages == 1
    assert result.text_pages == 0
    assert result.ocr_pages == 1
    assert result.qr_payloads == ()


def test_invalid_image(limits):
    with pytest.raises(InvalidFile):
        extract(b"invalid image", limits=limits)


def test_unsupported_image(limits):
    with pytest.raises(InvalidFile):
        extract(make_image("BMP"), limits=limits)


def test_pixel_limit(limits):
    small_limits = replace(
        limits,
        max_image_pixels=100,
    )

    with pytest.raises(ExtractionLimitExceeded):
        extract(
            make_image(size=(100, 100)),
            limits=small_limits,
        )


def test_bytes_limit(limits):
    small_limits = replace(limits, max_bytes=10)

    with pytest.raises(FileTooLarge):
        extract(make_image(), limits=small_limits)


def test_chars_limit(limits, mock_ocr):
    small_limits = replace(limits, max_chars=5)

    with pytest.raises(FileTooLarge):
        extract(make_image(), limits=small_limits)


def test_ocr_unavailable(limits, monkeypatch):
    def fake_ocr(*args, **kwargs):
        raise pdf_parser.OcrUnavailable("OCR недоступен")

    monkeypatch.setattr(
        pdf_parser,
        "ocr_image",
        fake_ocr,
    )

    with pytest.raises(ExtractorUnavailable):
        extract(make_image(), limits=limits)


def test_ocr_failed(limits, monkeypatch):
    def fake_ocr(*args, **kwargs):
        raise pdf_parser.OcrFailed("Ошибка OCR")

    monkeypatch.setattr(
        pdf_parser,
        "ocr_image",
        fake_ocr,
    )

    with pytest.raises(ExtractionFailed):
        extract(make_image(), limits=limits)


def test_qr_payload(limits):
    payload = "https://example.org/verify"
    image = make_qr(payload)

    payloads, warnings = decode_qr_payloads(
        image,
        limits=limits,
    )

    assert payloads == (payload,)
    assert warnings == ()


def test_image_with_qr(limits, mock_ocr):
    payload = "https://example.org/verify"
    image = make_qr(payload)

    result = extract(
        image_bytes(image),
        limits=limits,
    )

    assert "Тестовый текст" in result.text
    assert payload in result.text
    assert result.qr_payloads == (payload,)


def test_no_qr(limits):
    image = Image.new("L", (200, 200), 255)

    payloads, warnings = decode_qr_payloads(
        image,
        limits=limits,
    )

    assert payloads == ()
    assert warnings == ()


def test_multiple_qr(limits):
    first = make_qr("https://example.org/one")
    second = make_qr("https://example.org/two")

    image = Image.new(
        "L",
        (
            first.width + second.width + 80,
            max(first.height, second.height) + 40,
        ),
        255,
    )

    image.paste(first, (20, 20))
    image.paste(second, (first.width + 60, 20))

    payloads, _ = decode_qr_payloads(
        image,
        limits=limits,
    )

    assert len(payloads) == 2
    assert set(payloads) == {
        "https://example.org/one",
        "https://example.org/two",
    }


def test_duplicate_qr(limits):
    payload = "https://example.org/verify"
    qr = make_qr(payload)

    image = Image.new(
        "L",
        (qr.width * 2 + 80, qr.height + 40),
        255,
    )

    image.paste(qr, (20, 20))
    image.paste(qr, (qr.width + 60, 20))

    payloads, _ = decode_qr_payloads(
        image,
        limits=limits,
    )

    assert payloads == (payload,)


def test_qr_payload_limit(limits):
    image = make_qr("A" * 100)

    small_limits = replace(
        limits,
        max_qr_payload_chars=10,
    )

    with pytest.raises(ExtractionLimitExceeded):
        decode_qr_payloads(
            image,
            limits=small_limits,
        )


def test_qr_unavailable(limits, monkeypatch):
    monkeypatch.setitem(
        sys.modules,
        "zxingcpp",
        None,
    )

    image = Image.new("L", (200, 200), 255)

    with pytest.raises(ExtractorUnavailable):
        decode_qr_payloads(
            image,
            limits=limits,
        )


def test_empty_ocr(limits, monkeypatch):
    monkeypatch.setattr(
        pdf_parser,
        "ocr_image",
        lambda *args, **kwargs: "",
    )

    result = extract(
        make_image(),
        limits=limits,
    )

    assert result.text == ""
    assert result.warnings

def test_qr_fallback(monkeypatch, limits):
    import sys
    from types import ModuleType, SimpleNamespace
    from backend.extractors.qr import decode_qr_payloads

    package = ModuleType("pyzbar")
    module = ModuleType("pyzbar.pyzbar")

    module.ZBarSymbol = SimpleNamespace(QRCODE=1)
    module.decode = lambda *args, **kwargs: [
        SimpleNamespace(data=b"https://example.org/verify")
    ]

    monkeypatch.setitem(sys.modules, "zxingcpp", None)
    monkeypatch.setitem(sys.modules, "pyzbar", package)
    monkeypatch.setitem(sys.modules, "pyzbar.pyzbar", module)

    payloads, warnings = decode_qr_payloads(
        None,
        limits=limits,
    )

    assert payloads == ("https://example.org/verify",)
    assert warnings == ()

def test_image_ocr_parameters(monkeypatch, limits):
    import io
    from PIL import Image
    from backend import pdf_parser
    from backend.extractors.image import extract

    buffer = io.BytesIO()
    Image.new("RGB", (100, 100), "white").save(
        buffer, format="PNG"
    )

    def fake_ocr(image, **kwargs):
        assert image.mode == "L"
        assert kwargs == {
            "language": limits.ocr_language,
            "timeout": limits.ocr_timeout,
            "tesseract_cmd": limits.tesseract_cmd,
        }
        return "Sample text"

    monkeypatch.setattr(
        pdf_parser, "ocr_image", fake_ocr
    )

    result = extract(buffer.getvalue(), limits=limits)

    assert result.text == "Sample text"


def test_image_exif_orientation(monkeypatch, limits):
    import io
    from PIL import Image
    from backend import pdf_parser
    from backend.extractors.image import extract

    source = Image.new("RGB", (100, 200), "white")
    exif = source.getexif()
    exif[274] = 6

    buffer = io.BytesIO()
    source.save(buffer, format="JPEG", exif=exif)

    def fake_ocr(image, **kwargs):
        assert image.size == (200, 100)
        return "Sample text"

    monkeypatch.setattr(
        pdf_parser, "ocr_image", fake_ocr
    )

    result = extract(buffer.getvalue(), limits=limits)

    assert result.text == "Sample text"