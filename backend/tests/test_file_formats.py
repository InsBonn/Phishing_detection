"""Тесты определения форматов, загрузки файлов, CSV и OpenAPI."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend import pdf_parser
from backend.api import create_app
from backend.config import Settings
from backend.extractors import dispatch
from backend.extractors.base import CsvRecord, ExtractedDocument, ParsedCsv

PDF_BYTES = (
    b"%PDF-1.4\n"
    b"%\xe2\xe3\xcf\xd3\n"
    b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
    b"trailer\n<< /Root 1 0 R >>\n%%EOF\n"
)
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 24
TEXT = (
    "URGENT! Your account will be suspended. "
    "Verify your password at http://example.com/login immediately."
)
TEXT_EMAIL = (
    "Subject: Hello\n\n"
    "Please review the attached invoice and contact support if needed."
)
TEXT_PHISHING = (
    "Subject: Urgent account verification\n\n"
    "Confirm your credentials immediately at http://example.com/verify!"
)


def _zip_bytes(entries: Sequence[str]) -> bytes:
    """Собирает ZIP-архив в памяти с заданными именами файлов."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in entries:
            archive.writestr(name, "<document/>")
    return buffer.getvalue()


@contextmanager
def _client_with(settings: Settings, **changes: Any) -> Iterator[TestClient]:
    """Создаёт клиент с изменёнными настройками и запущенным lifespan."""
    application = create_app(settings=replace(settings, **changes))
    with TestClient(application) as test_client:
        yield test_client


@pytest.fixture()
def client_with(
    settings: Settings,
) -> Callable[..., Any]:
    """Фабрика клиентов с точечными изменениями ``Settings``."""

    def factory(**changes: Any) -> Any:
        return _client_with(settings, **changes)

    return factory


def _patch_pdf_extract(
    monkeypatch: pytest.MonkeyPatch,
    result: pdf_parser.PdfText | None = None,
    error: Exception | None = None,
) -> dict[str, Any]:
    """Подменяет ``pdf_parser.extract_text`` и запоминает аргументы вызова."""
    seen: dict[str, Any] = {}

    def fake_extract(data: bytes, **kwargs: Any) -> pdf_parser.PdfText:
        seen["data"] = data
        seen["kwargs"] = kwargs
        if error is not None:
            raise error
        assert result is not None
        return result

    monkeypatch.setattr(pdf_parser, "extract_text", fake_extract)
    return seen


def _patch_document_extract(
    monkeypatch: pytest.MonkeyPatch,
    result: ExtractedDocument,
) -> list[dict[str, Any]]:
    """Подменяет ``dispatch.extract_document`` для не-PDF документа."""
    calls: list[dict[str, Any]] = []

    def fake_extract(
        data: bytes,
        format_name: str,
        *,
        limits: Any,
    ) -> ExtractedDocument:
        calls.append({"data": data, "format": format_name, "limits": limits})
        return result

    monkeypatch.setattr(dispatch, "extract_document", fake_extract)
    return calls


def _patch_csv_parse(
    monkeypatch: pytest.MonkeyPatch,
    result: ParsedCsv,
) -> dict[str, Any]:
    """Подменяет ``dispatch.parse_csv`` и запоминает аргументы вызова."""
    seen: dict[str, Any] = {}

    def fake_parse(
        data: bytes,
        *,
        limits: Any,
        mode: str,
        text_column: str | None = None,
    ) -> ParsedCsv:
        seen["data"] = data
        seen["limits"] = limits
        seen["mode"] = mode
        seen["text_column"] = text_column
        return result

    monkeypatch.setattr(dispatch, "parse_csv", fake_parse)
    return seen


# ---------------------------------------------------------------------------
# detect_format
# ---------------------------------------------------------------------------


def test_detect_format_pdf_with_leading_whitespace() -> None:
    assert dispatch.detect_format(b"  \n\t%PDF-1.7\nbody") == "pdf"


def test_detect_format_image_magic() -> None:
    assert dispatch.detect_format(PNG_BYTES) == "png"
    assert dispatch.detect_format(JPEG_BYTES) == "jpg"


def test_detect_format_docx_zip() -> None:
    data = _zip_bytes(["word/document.xml", "[Content_Types].xml"])
    assert dispatch.detect_format(data) == "docx"


def test_detect_format_non_docx_and_broken_zip() -> None:
    assert dispatch.detect_format(_zip_bytes(["hello.txt"])) is None
    assert dispatch.detect_format(_zip_bytes(["word/other.xml"])) is None
    assert dispatch.detect_format(b"PK\x03\x04broken-zip-data") is None


def test_detect_format_csv_by_filename_case_insensitive() -> None:
    assert dispatch.detect_format(b"email,label\n", "Emails.CSV") == "csv"
    assert dispatch.detect_format(b"email,label\n", "report.CsV") == "csv"
    assert dispatch.detect_format(b"email,label\n", "report.txt") is None


def test_detect_format_unknown_bytes_returns_none() -> None:
    assert dispatch.detect_format(b"just plain text") is None
    assert dispatch.detect_format(b"") is None


def test_detect_format_unknown_extension_returns_none() -> None:
    assert dispatch.detect_format(b"not a document", "note.bin") is None


def test_detect_format_accepts_buffer_types() -> None:
    assert dispatch.detect_format(bytearray(PDF_BYTES)) == "pdf"
    assert dispatch.detect_format(memoryview(PDF_BYTES)) == "pdf"


@pytest.mark.parametrize("value", ["text", 123, None])
def test_detect_format_rejects_non_bytes(value: Any) -> None:
    with pytest.raises(TypeError):
        dispatch.detect_format(value)


# ---------------------------------------------------------------------------
# /check/files
# ---------------------------------------------------------------------------


def test_files_rejects_unknown_binary(client: TestClient) -> None:
    response = client.post(
        "/check/files",
        files=[("files", ("note.bin", b"unknown data", "application/octet-stream"))],
    )

    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "unsupported_format"
    assert "note.bin" in body["detail"]


def test_files_rejects_csv_directing_to_csv_endpoint(client: TestClient) -> None:
    response = client.post(
        "/check/files",
        files=[("files", ("data.CSV", b"email,label\n", "text/csv"))],
    )

    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "unsupported_format"
    assert "/check/csv" in body["detail"]


def test_files_rejects_too_many_files(
    client_with: Callable[..., Any],
) -> None:
    with client_with(max_files=1) as local_client:
        response = local_client.post(
            "/check/files",
            files=[
                ("files", ("first.pdf", PDF_BYTES, "application/pdf")),
                ("files", ("second.pdf", PDF_BYTES, "application/pdf")),
            ],
        )

    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "too_many_files"
    assert "1" in body["detail"]


def test_files_rejects_too_large_file(
    client_with: Callable[..., Any],
) -> None:
    payload = b"%PDF-1.4\n" + b"x" * 20
    with client_with(max_file_bytes=16) as local_client:
        response = local_client.post(
            "/check/files",
            files=[("files", ("big.pdf", payload, "application/pdf"))],
        )

    assert response.status_code == 413, response.text
    body = response.json()
    assert body["code"] == "file_too_large"
    assert "16" in body["detail"]


def test_files_classifies_pdf(
    client: TestClient,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = _patch_pdf_extract(
        monkeypatch,
        result=pdf_parser.PdfText(
            text=TEXT,
            pages=1,
            text_pages=1,
            ocr_pages=0,
        ),
    )
    response = client.post(
        "/check/files",
        files=[("files", ("doc.pdf", PDF_BYTES, "application/pdf"))],
        data={"include_explanation": "false"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    assert body["phishing_count"] + body["safe_count"] == 1
    document = body["results"][0]
    assert document["filename"] == "doc.pdf"
    assert document["format"] == "pdf"
    assert document["text_chars"] == len(TEXT)
    assert document["pages"] == 1
    assert document["text_pages"] == 1
    assert document["ocr_pages"] == 0
    assert document["qr_payloads"] == []
    assert document["result"]["verdict"] in {"safe", "phishing"}
    assert document["result"]["explanations"] == []
    assert seen["data"] == PDF_BYTES
    assert seen["kwargs"]["max_pages"] == settings.max_pdf_pages


def test_files_reports_pdf_ocr_warning(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_pdf_extract(
        monkeypatch,
        result=pdf_parser.PdfText(
            text=TEXT,
            pages=2,
            text_pages=1,
            ocr_pages=1,
        ),
    )
    response = client.post(
        "/check/files",
        files=[("files", ("scan.pdf", PDF_BYTES, "application/pdf"))],
        data={"include_explanation": "false"},
    )

    assert response.status_code == 200, response.text
    document = response.json()["results"][0]
    assert document["pages"] == 2
    assert document["text_pages"] == 1
    assert document["ocr_pages"] == 1
    warnings = document["result"]["warnings"]
    assert any("OCR" in warning for warning in warnings), warnings
    assert any("1 из 2" in warning for warning in warnings), warnings


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (pdf_parser.PdfTextLimit("текст длиннее лимита"), 413, "file_too_large"),
        (pdf_parser.InvalidPdf("повреждённый файл"), 422, "invalid_file"),
    ],
)
def test_files_maps_pdf_errors(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    status: int,
    code: str,
) -> None:
    _patch_pdf_extract(monkeypatch, error=error)
    response = client.post(
        "/check/files",
        files=[("files", ("bad.pdf", PDF_BYTES, "application/pdf"))],
    )

    assert response.status_code == status, response.text
    body = response.json()
    assert body["code"] == code
    assert "bad.pdf" in body["detail"]


def test_files_propagates_non_pdf_document_metadata(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    extracted = ExtractedDocument(
        text=TEXT,
        format="png",
        warnings=("OCR выполнен.",),
        ocr_pages=1,
        qr_payloads=("http://evil.example",),
    )
    calls = _patch_document_extract(monkeypatch, extracted)
    response = client.post(
        "/check/files",
        files=[("files", ("scan.png", PNG_BYTES, "image/png"))],
        data={"include_explanation": "false"},
    )

    assert response.status_code == 200, response.text
    assert calls and calls[0]["format"] == "png"
    assert calls[0]["data"] == PNG_BYTES
    document = response.json()["results"][0]
    assert document["format"] == "png"
    assert document["text_chars"] == len(TEXT)
    assert document["qr_payloads"] == ["http://evil.example"]
    assert document["ocr_pages"] == 1
    assert "OCR выполнен." in document["result"]["warnings"]


# ---------------------------------------------------------------------------
# /check/csv
# ---------------------------------------------------------------------------


def test_csv_feature_rows_classified(
    client: TestClient,
    settings: Settings,
    samples: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parsed = ParsedCsv(
        records=(
            CsvRecord(row_number=1, features=samples["safe"].features),
            CsvRecord(row_number=2, features=samples["phishing"].features),
        ),
        mode="features",
        warnings=("Заголовок CSV распознан.",),
    )
    seen = _patch_csv_parse(monkeypatch, parsed)
    payload = b"char_count,word_count\n1,2\n"
    response = client.post(
        "/check/csv",
        files=[("file", ("emails.csv", payload, "text/csv"))],
        data={"mode": "features", "include_explanation": "false"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2
    assert [item["verdict"] for item in body["results"]] == ["safe", "phishing"]
    assert body["phishing_count"] == 1
    assert body["safe_count"] == 1
    assert body["warnings"] == ["Заголовок CSV распознан."]
    assert body["mode"] == "features"
    assert body["text_column"] is None
    assert all(item["explanations"] == [] for item in body["results"])
    assert all(item["warnings"] == [] for item in body["results"])
    assert seen["data"] == payload
    assert seen["mode"] == "features"
    assert seen["text_column"] is None
    assert seen["limits"].max_csv_rows == settings.max_csv_rows


def test_csv_text_rows_classified(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parsed = ParsedCsv(
        records=(
            CsvRecord(row_number=1, email_text=TEXT_EMAIL),
            CsvRecord(row_number=2, email_text=TEXT_PHISHING),
        ),
        mode="text",
        text_column="body",
    )
    seen = _patch_csv_parse(monkeypatch, parsed)
    response = client.post(
        "/check/csv",
        files=[("file", ("messages.csv", b"body\n...\n", "text/csv"))],
        data={
            "mode": "text",
            "text_column": "body",
            "include_explanation": "false",
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2
    assert body["phishing_count"] + body["safe_count"] == 2
    assert body["mode"] == "text"
    assert body["text_column"] == "body"
    assert all(
        item["verdict"] in {"safe", "phishing"} for item in body["results"]
    )
    assert seen["mode"] == "text"
    assert seen["text_column"] == "body"


def test_csv_reports_invalid_features_row(
    client: TestClient,
    samples: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invalid = {**samples["safe"].features, "unknown_feature": 1.0}
    parsed = ParsedCsv(
        records=(CsvRecord(row_number=2, features=invalid),),
        mode="features",
    )
    _patch_csv_parse(monkeypatch, parsed)
    response = client.post(
        "/check/csv",
        files=[("file", ("emails.csv", b"bad\n", "text/csv"))],
        data={"mode": "features"},
    )

    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "invalid_features"
    assert "Строка 2" in body["detail"]


def test_csv_reports_missing_email_text_row(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parsed = ParsedCsv(
        records=(CsvRecord(row_number=3, email_text=None),),
        mode="text",
    )
    _patch_csv_parse(monkeypatch, parsed)
    response = client.post(
        "/check/csv",
        files=[("file", ("messages.csv", b"body\n\n", "text/csv"))],
        data={"mode": "text"},
    )

    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "invalid_file"
    assert "Строка 3" in body["detail"]


def test_csv_rejects_empty_records(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_csv_parse(
        monkeypatch,
        ParsedCsv(records=(), mode="text", warnings=("Нет данных.",)),
    )
    response = client.post(
        "/check/csv",
        files=[("file", ("empty.csv", b"body\n", "text/csv"))],
        data={"mode": "text"},
    )

    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "invalid_file"
    assert "empty.csv" in body["detail"]


def test_csv_rejects_row_limit(
    client_with: Callable[..., Any],
    samples: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    records = tuple(
        CsvRecord(row_number=index, features=samples["safe"].features)
        for index in range(1, 4)
    )
    _patch_csv_parse(
        monkeypatch,
        ParsedCsv(records=records, mode="features"),
    )
    with client_with(max_csv_rows=2) as local_client:
        response = local_client.post(
            "/check/csv",
            files=[("file", ("many.csv", b"a,b\n1,2\n3,4\n5,6\n", "text/csv"))],
            data={"mode": "features"},
        )

    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "invalid_request"
    assert "3" in body["detail"]
    assert "2" in body["detail"]


def test_csv_rejects_too_large_file(
    client_with: Callable[..., Any],
) -> None:
    with client_with(max_file_bytes=8) as local_client:
        response = local_client.post(
            "/check/csv",
            files=[
                ("file", ("big.csv", b"email_text\nhello world\n", "text/csv"))
            ],
            data={"mode": "text"},
        )

    assert response.status_code == 413, response.text
    body = response.json()
    assert body["code"] == "file_too_large"
    assert "big.csv" in body["detail"]


def test_csv_rejects_invalid_mode(client: TestClient) -> None:
    response = client.post(
        "/check/csv",
        files=[("file", ("emails.csv", b"a,b\n1,2\n", "text/csv"))],
        data={"mode": "bogus"},
    )

    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == "validation_error"
    assert any("mode" in detail["loc"] for detail in body["detail"])


# ---------------------------------------------------------------------------
# OpenAPI и /status
# ---------------------------------------------------------------------------


def test_openapi_lists_file_and_csv_routes(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200, response.text
    spec = response.json()
    assert "/check/files" in spec["paths"]
    assert "/check/csv" in spec["paths"]


def test_openapi_marks_upload_fields_as_binary(client: TestClient) -> None:
    spec = client.get("/openapi.json").json()
    schemas = spec["components"]["schemas"]

    files = schemas["Body_check_files_check_files_post"]["properties"]["files"]
    assert files["type"] == "array"
    assert files["items"]["type"] == "string"
    assert files["items"]["format"] == "binary"
    assert "contentMediaType" not in files["items"]

    csv_file = schemas["Body_check_csv_check_csv_post"]["properties"]["file"]
    assert csv_file["type"] == "string"
    assert csv_file["format"] == "binary"
    assert "contentMediaType" not in csv_file


def test_status_exposes_new_counters(client: TestClient) -> None:
    response = client.get("/status")
    assert response.status_code == 200, response.text
    counters = response.json()["counters"]
    for name in (
        "file_requests_total",
        "file_documents_total",
        "csv_requests_total",
    ):
        assert name in counters, name
        assert isinstance(counters[name], int)
        assert counters[name] >= 0
