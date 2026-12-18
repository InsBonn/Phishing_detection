"""Тесты PDF-конвейера, OCR-маршрута и отображения ошибок."""

from __future__ import annotations

import importlib.util
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from backend import errors, pdf_parser
from backend.config import Settings
from backend.service import DetectorService

PDF_BYTES = (
    b"%PDF-1.4\n"
    b"%\xe2\xe3\xcf\xd3\n"
    b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
    b"trailer\n<< /Root 1 0 R >>\n%%EOF\n"
)
TEXT = (
    "URGENT! Your account will be suspended. "
    "Verify your password at http://example.com/login immediately."
)
LONG_PAGE_TEXT = (
    "Dear customer, your invoice is attached. "
    "Please review the document and contact support if needed."
)
OCR_TEXT = "URGENT! Verify your password immediately at http://example.com"


class _FakeTextPage:
    def __init__(self, text: str) -> None:
        self._text = text

    def get_text_range(self) -> str:
        return self._text

    def close(self) -> None:
        pass


class _FakeImage:
    def convert(self, mode: str) -> "_FakeImage":
        return self


class _FakeBitmap:
    def to_pil(self) -> _FakeImage:
        return _FakeImage()

    def close(self) -> None:
        pass


class _FakePage:
    def __init__(self, text: str) -> None:
        self._text = text

    def get_textpage(self) -> _FakeTextPage:
        return _FakeTextPage(self._text)

    def render(self, scale: float = 1.0) -> _FakeBitmap:
        return _FakeBitmap()

    def close(self) -> None:
        pass


class _FakeDocument:
    def __init__(self, pages: list[_FakePage]) -> None:
        self._pages = pages
        self.closed = False

    def __len__(self) -> int:
        return len(self._pages)

    def __getitem__(self, index: int) -> _FakePage:
        return self._pages[index]

    def close(self) -> None:
        self.closed = True


class _FakePdfium:
    def __init__(self, texts: list[str]) -> None:
        self._texts = texts

    def PdfDocument(self, data: bytes) -> _FakeDocument:
        return _FakeDocument([_FakePage(text) for text in self._texts])


def _run_extract(
    monkeypatch: pytest.MonkeyPatch,
    texts: list[str],
    *,
    max_pages: int = 10,
    max_chars: int = 10_000,
    force_ocr: bool = False,
) -> tuple[pdf_parser.PdfText, list[dict[str, object]]]:
    fake = _FakePdfium(texts)
    monkeypatch.setattr(pdf_parser, "_load_pdfium", lambda: fake)
    calls: list[dict[str, object]] = []

    def fake_ocr(image: object, **kwargs: object) -> str:
        calls.append(kwargs)
        return OCR_TEXT

    monkeypatch.setattr(pdf_parser, "ocr_image", fake_ocr)
    result = pdf_parser.extract_text(
        PDF_BYTES,
        max_pages=max_pages,
        max_chars=max_chars,
        force_ocr=force_ocr,
    )
    return result, calls


def _pdf_text(
    text: str = TEXT,
    *,
    pages: int = 2,
    text_pages: int = 1,
    ocr_pages: int = 1,
) -> pdf_parser.PdfText:
    return pdf_parser.PdfText(
        text=text,
        pages=pages,
        text_pages=text_pages,
        ocr_pages=ocr_pages,
    )


def _patch_extract(
    monkeypatch: pytest.MonkeyPatch,
    result: pdf_parser.PdfText | None = None,
) -> dict[str, object]:
    """Подменяет разбор PDF, чтобы проверять сервис без pypdfium2 и tesseract."""
    seen: dict[str, object] = {}

    def fake_extract(data: bytes, **kwargs: object) -> pdf_parser.PdfText:
        seen.update(kwargs)
        seen["bytes"] = data
        return result if result is not None else _pdf_text()

    monkeypatch.setattr(pdf_parser, "extract_text", fake_extract)
    return seen


def test_looks_like_pdf_accepts_signature() -> None:
    assert pdf_parser.looks_like_pdf(PDF_BYTES)
    assert pdf_parser.looks_like_pdf(b"  \n" + PDF_BYTES)


def test_looks_like_pdf_rejects_other_data() -> None:
    assert not pdf_parser.looks_like_pdf(b"")
    assert not pdf_parser.looks_like_pdf(b"hello world")
    assert not pdf_parser.looks_like_pdf(b"PK\x03\x04zip")


def test_extract_text_rejects_non_pdf() -> None:
    with pytest.raises(pdf_parser.InvalidPdf):
        pdf_parser.extract_text(b"not a pdf", max_pages=5, max_chars=100)


@pytest.mark.skipif(
    importlib.util.find_spec("pypdfium2") is not None,
    reason="pypdfium2 установлен, проверяется реальный разбор PDF",
)
def test_extract_text_reports_missing_pdfium() -> None:
    with pytest.raises(pdf_parser.PdfSupportUnavailable):
        pdf_parser.extract_text(PDF_BYTES, max_pages=5, max_chars=100)


def test_extract_text_uses_text_layer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result, calls = _run_extract(monkeypatch, [LONG_PAGE_TEXT, LONG_PAGE_TEXT])

    assert result.pages == 2
    assert result.text_pages == 2
    assert result.ocr_pages == 0
    assert calls == []
    assert result.text.count(LONG_PAGE_TEXT) == 2


def test_extract_text_recognizes_scanned_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result, calls = _run_extract(monkeypatch, ["", "7"])

    assert result.pages == 2
    assert result.text_pages == 0
    assert result.ocr_pages == 2
    assert len(calls) == 2
    assert result.text.count(OCR_TEXT) == 2


def test_extract_text_force_ocr_processes_all_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result, calls = _run_extract(monkeypatch, [LONG_PAGE_TEXT], force_ocr=True)

    assert result.text_pages == 0
    assert result.ocr_pages == 1
    assert len(calls) == 1
    assert result.text == OCR_TEXT


def test_extract_text_rejects_too_many_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(pdf_parser.PdfPagesLimit):
        _run_extract(monkeypatch, [LONG_PAGE_TEXT] * 3, max_pages=2)


def test_extract_text_rejects_too_long_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(pdf_parser.PdfTextLimit):
        _run_extract(monkeypatch, [LONG_PAGE_TEXT], max_chars=10)


def test_extract_text_reports_broken_document(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class BrokenPdfium:
        def PdfDocument(self, data: bytes) -> None:
            raise ValueError("bad xref")

    monkeypatch.setattr(pdf_parser, "_load_pdfium", lambda: BrokenPdfium())
    with pytest.raises(pdf_parser.InvalidPdf):
        pdf_parser.extract_text(PDF_BYTES, max_pages=5, max_chars=100)


@pytest.mark.skipif(
    importlib.util.find_spec("pytesseract") is not None,
    reason="pytesseract установлен, проверяется реальный OCR",
)
def test_ocr_image_reports_missing_pytesseract() -> None:
    with pytest.raises(pdf_parser.OcrUnavailable):
        pdf_parser.ocr_image(object())


def _minimal_pdf(text: str) -> bytes:
    """Собирает одностраничный PDF с текстовым слоем без внешних библиотек."""
    stream = b"BT /F1 24 Tf 72 700 Td (" + text.encode("ascii") + b") Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n"
        + stream
        + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    document = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(document))
        document += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(document)
    document += f"xref\n0 {len(objects) + 1}\n".encode()
    document += b"0000000000 65535 f \n"
    for offset in offsets:
        document += f"{offset:010d} 00000 n \n".encode()
    document += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(document)


@pytest.mark.skipif(
    importlib.util.find_spec("pypdfium2") is None,
    reason="pypdfium2 не установлен, реальный разбор PDF недоступен",
)
def test_pdf_endpoint_parses_real_text_pdf(client: TestClient) -> None:
    response = client.post(
        "/check/pdf",
        files=[
            (
                "files",
                (
                    "real.pdf",
                    _minimal_pdf("URGENT verify your password immediately"),
                    "application/pdf",
                ),
            )
        ],
        data={"include_explanation": "false"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    document = body["results"][0]
    assert document["pages"] == 1
    assert document["text_pages"] == 1
    assert document["ocr_pages"] == 0
    assert document["text_chars"] > 0


def test_openapi_marks_pdf_field_as_binary(client: TestClient) -> None:
    """Swagger UI показывает выбор файлов только при format: binary."""
    spec = client.get("/openapi.json").json()
    schema = spec["components"]["schemas"]["Body_check_pdf_check_pdf_post"]
    files = schema["properties"]["files"]

    assert files["type"] == "array"
    assert files["items"]["type"] == "string"
    assert files["items"]["format"] == "binary"
    assert "contentMediaType" not in files["items"]


def test_pdf_endpoint_classifies_single_file(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_extract(monkeypatch)
    response = client.post(
        "/check/pdf",
        files=[("files", ("scan.pdf", PDF_BYTES, "application/pdf"))],
        data={"include_explanation": "false"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    assert body["phishing_count"] + body["safe_count"] == 1
    document = body["results"][0]
    assert document["filename"] == "scan.pdf"
    assert document["pages"] == 2
    assert document["text_pages"] == 1
    assert document["ocr_pages"] == 1
    assert document["text_chars"] == len(TEXT)
    assert document["result"]["verdict"] in {"safe", "phishing"}
    assert 0.0 <= document["result"]["score"] <= 1.0
    assert document["result"]["explanations"] == []
    assert any("OCR" in warning for warning in document["result"]["warnings"])


def test_pdf_endpoint_accepts_multiple_files(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_extract(monkeypatch, _pdf_text(text=TEXT, pages=1, text_pages=1, ocr_pages=0))
    response = client.post(
        "/check/pdf",
        files=[
            ("files", ("first.pdf", PDF_BYTES, "application/pdf")),
            ("files", ("second.pdf", PDF_BYTES, "application/pdf")),
        ],
        data={"include_explanation": "false", "top_k": "3"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2
    assert [item["filename"] for item in body["results"]] == ["first.pdf", "second.pdf"]
    assert body["phishing_count"] + body["safe_count"] == 2


def test_pdf_endpoint_rejects_non_pdf(client: TestClient) -> None:
    response = client.post(
        "/check/pdf",
        files=[("files", ("note.txt", b"just text", "text/plain"))],
    )

    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "invalid_pdf"
    assert "note.txt" in body["detail"]


def test_pdf_endpoint_rejects_too_many_files(client: TestClient) -> None:
    files = [
        ("files", (f"scan-{index}.pdf", PDF_BYTES, "application/pdf"))
        for index in range(11)
    ]
    response = client.post("/check/pdf", files=files)

    assert response.status_code == 422, response.text
    assert response.json()["code"] == "too_many_files"


def test_pdf_endpoint_degraded_returns_503(degraded_client: TestClient) -> None:
    response = degraded_client.post(
        "/check/pdf",
        files=[("files", ("scan.pdf", PDF_BYTES, "application/pdf"))],
    )

    assert response.status_code == 503, response.text
    assert response.json()["code"] == "model_unavailable"


def test_pdf_service_maps_page_limit_to_invalid_pdf(
    service: DetectorService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_extract(data: bytes, **kwargs: object) -> pdf_parser.PdfText:
        raise pdf_parser.PdfPagesLimit("в PDF 40 страниц, допустимо не больше 20")

    monkeypatch.setattr(pdf_parser, "extract_text", fake_extract)
    with pytest.raises(errors.InvalidPdf):
        service.check_pdfs([("big.pdf", PDF_BYTES)])


def test_pdf_service_maps_ocr_unavailable(
    service: DetectorService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_extract(data: bytes, **kwargs: object) -> pdf_parser.PdfText:
        raise pdf_parser.OcrUnavailable("бинарник tesseract не найден")

    monkeypatch.setattr(pdf_parser, "extract_text", fake_extract)
    with pytest.raises(errors.OcrUnavailable):
        service.check_pdfs([("scan.pdf", PDF_BYTES)])


def test_pdf_service_rejects_oversized_file(settings: Settings) -> None:
    small_limits = replace(settings, max_pdf_bytes=10)
    service = DetectorService.from_settings(small_limits)
    with pytest.raises(errors.PdfTooLarge):
        service.check_pdfs([("big.pdf", PDF_BYTES + b"x" * 100)])


def test_pdf_service_passes_ocr_settings(
    service: DetectorService,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = _patch_extract(monkeypatch)
    service.check_pdfs(
        [("scan.pdf", PDF_BYTES)],
        include_explanation=False,
        top_k=2,
        force_ocr=True,
    )

    assert seen["force_ocr"] is True
    assert seen["max_pages"] == settings.max_pdf_pages
    assert seen["max_chars"] == settings.max_email_chars
    assert seen["dpi"] == settings.pdf_ocr_dpi
    assert seen["language"] == settings.ocr_language
