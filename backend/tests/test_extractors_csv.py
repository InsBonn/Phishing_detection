from __future__ import annotations

import csv
import io
from dataclasses import replace

import pytest

from backend.extractors.base import (
    ExtractLimits,
    InvalidFile,
    FileTooLarge,
    ExtractionLimitExceeded,
    ExtractionFailed,
    ParsedCsv,
)
from backend.extractors.csv import parse_csv
from backend.features import FEATURE_NAMES, RATIO_FEATURES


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


def make_features_csv(
    overrides=None,
    missing=None,
    extra=False,
):
    overrides = overrides or {}

    names = [
        name for name in FEATURE_NAMES
        if name != missing
    ]

    values = [
        overrides.get(name, "0.5")
        for name in names
    ]

    if extra:
        names.append("Email Type")
        values.append("Safe Email")

    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(names)
    writer.writerow(values)

    return buffer.getvalue().encode("utf-8")


def test_utf8_bom(limits):
    data = (
        "id,email_text,label\n"
        "1,Hello,safe\n"
        "2,World,safe\n"
    ).encode("utf-8-sig")

    result = parse_csv(
        data, limits=limits, mode="text"
    )

    assert isinstance(result, ParsedCsv)
    assert result.mode == "text"
    assert result.text_column == "email_text"
    assert len(result.records) == 2
    assert result.records[0].email_text == "Hello"
    assert result.records[1].email_text == "World"
    assert result.records[0].features is None


def test_cp1251(limits):
    data = (
        "id;email_text\n"
        "1;Привет\n"
        "2;Проверка письма\n"
    ).encode("cp1251")

    result = parse_csv(
        data, limits=limits, mode="text"
    )

    assert result.records[0].email_text == "Привет"
    assert result.records[1].email_text == "Проверка письма"
    assert any("cp1251" in w for w in result.warnings)


@pytest.mark.parametrize(
    "delimiter",
    [",", ";", "\t", "|"],
)
def test_delimiters(limits, delimiter):
    data = (
        f"id{delimiter}email_text\n"
        f"1{delimiter}Hello\n"
        f"2{delimiter}World\n"
    ).encode()

    result = parse_csv(
        data, limits=limits, mode="text"
    )

    assert len(result.records) == 2
    assert result.records[0].email_text == "Hello"


def test_quoted_text(limits):
    data = (
        'id,email_text\n'
        '1,"Hello, world"\n'
        '2,"First line\nSecond line"\n'
    ).encode()

    result = parse_csv(
        data, limits=limits, mode="text"
    )

    assert result.records[0].email_text == "Hello, world"
    assert result.records[1].email_text == (
        "First line\nSecond line"
    )


def test_explicit_column(limits):
    data = b"id,subject,body\n1,Title,Message\n"

    result = parse_csv(
        data,
        limits=limits,
        mode="text",
        text_column="subject",
    )

    assert result.text_column == "subject"
    assert result.records[0].email_text == "Title"


def test_missing_text_column(limits):
    data = b"id,text\n1,Hello\n"

    with pytest.raises(InvalidFile):
        parse_csv(
            data,
            limits=limits,
            mode="text",
            text_column="unknown",
        )


def test_candidate_priority(limits):
    data = (
        b"subject,body,email_text\n"
        b"Title,Message,Selected\n"
    )

    result = parse_csv(
        data, limits=limits, mode="text"
    )

    assert result.text_column == "email_text"
    assert result.records[0].email_text == "Selected"


def test_case_insensitive_column(limits):
    data = b"id,EMAIL_TEXT\n1,Hello\n"

    result = parse_csv(
        data, limits=limits, mode="text"
    )

    assert result.text_column == "EMAIL_TEXT"
    assert result.records[0].email_text == "Hello"


def test_longest_column(limits):
    data = (
        b"id,description,note\n"
        b"1,Long email message,Short\n"
        b"2,Another long message,Small\n"
    )

    result = parse_csv(
        data, limits=limits, mode="text"
    )

    assert result.text_column == "description"


def test_equal_column_lengths(limits):
    data = b"first,second\nabc,xyz\n"

    result = parse_csv(
        data, limits=limits, mode="text"
    )

    assert result.text_column == "first"


def test_row_numbers(limits):
    data = (
        b"id,email_text\n"
        b"1,First\n"
        b"\n"
        b",\n"
        b"2,Second\n"
    )

    result = parse_csv(
        data, limits=limits, mode="text"
    )

    assert len(result.records) == 2
    assert result.records[0].row_number == 1
    assert result.records[1].row_number == 4


def test_missing_cell(limits):
    data = b"id,email_text\n1\n"

    result = parse_csv(
        data, limits=limits, mode="text"
    )

    assert result.records[0].email_text == ""


def test_row_limit(limits):
    data = b"email_text\nFirst\nSecond\n"

    with pytest.raises(ExtractionLimitExceeded):
        parse_csv(
            data,
            limits=replace(limits, max_csv_rows=1),
            mode="text",
        )


def test_bytes_limit(limits):
    data = b"email_text\nHello\n"

    with pytest.raises(FileTooLarge):
        parse_csv(
            data,
            limits=replace(limits, max_bytes=5),
            mode="text",
        )


def test_chars_limit(limits):
    data = b"email_text\nHello\n"

    with pytest.raises(FileTooLarge):
        parse_csv(
            data,
            limits=replace(limits, max_chars=5),
            mode="text",
        )


def test_features_mode(limits):
    data = make_features_csv(extra=True)

    result = parse_csv(
        data, limits=limits, mode="features"
    )

    assert result.mode == "features"
    assert result.text_column is None
    assert len(result.records) == 1

    record = result.records[0]

    assert record.row_number == 1
    assert record.email_text is None
    assert len(record.features) == 35
    assert list(record.features) == list(FEATURE_NAMES)
    assert "Email Type" not in record.features

    assert all(
        isinstance(value, float)
        for value in record.features.values()
    )


def test_missing_feature(limits):
    data = make_features_csv(
        missing=FEATURE_NAMES[0]
    )

    with pytest.raises(InvalidFile):
        parse_csv(
            data, limits=limits, mode="features"
        )


@pytest.mark.parametrize(
    "value",
    ["", "abc", "-1", "nan", "inf", "-inf"],
)
def test_invalid_feature_value(limits, value):
    data = make_features_csv(
        overrides={FEATURE_NAMES[0]: value}
    )

    with pytest.raises(InvalidFile):
        parse_csv(
            data, limits=limits, mode="features"
        )


@pytest.mark.parametrize(
    "name",
    sorted(RATIO_FEATURES),
)
def test_ratio_limit(limits, name):
    data = make_features_csv(
        overrides={name: "1.5"}
    )

    with pytest.raises(InvalidFile):
        parse_csv(
            data, limits=limits, mode="features"
        )


@pytest.mark.parametrize(
    "data",
    [b"", b"   ", b"\n\n"],
)
def test_empty_file(limits, data):
    with pytest.raises(InvalidFile):
        parse_csv(
            data, limits=limits, mode="text"
        )


def test_header_only(limits):
    result = parse_csv(
        b"id,email_text\n",
        limits=limits,
        mode="text",
    )

    assert result.records == ()
    assert result.text_column == "email_text"


def test_duplicate_headers(limits):
    data = b"id,text, text\n1,Hello,World\n"

    with pytest.raises(InvalidFile):
        parse_csv(
            data, limits=limits, mode="text"
        )


def test_invalid_csv(limits):
    data = b'id,email_text\n1,"Unclosed quote\n'

    with pytest.raises(InvalidFile):
        parse_csv(
            data, limits=limits, mode="text"
        )


def test_invalid_mode(limits):
    with pytest.raises(ExtractionFailed):
        parse_csv(
            b"text\nHello\n",
            limits=limits,
            mode="unknown",
        )