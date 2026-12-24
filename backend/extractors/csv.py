from __future__ import annotations

import csv
import io
import math

from backend.extractors.base import (
    CsvMode,
    CsvRecord,
    ParsedCsv,
    ExtractLimits,
    InvalidFile,
    FileTooLarge,
    ExtractionLimitExceeded,
    ExtractionFailed,
)


_TEXT_COLUMNS = (
    "email_text",
    "text",
    "body",
    "email",
    "message",
    "content",
    "subject",
)


def _decode(
    data: bytes,
    limits: ExtractLimits,
) -> tuple[str, list[str]]:
    warnings = []

    try:
        decoded = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            decoded = data.decode("cp1251")
        except UnicodeDecodeError as exc:
            raise InvalidFile(
                "Не удалось определить кодировку CSV."
            ) from exc

        warnings.append(
            "CSV декодирован в кодировке cp1251."
        )

    if not decoded.strip():
        raise InvalidFile("CSV-файл пуст.")

    if len(decoded) > limits.max_chars:
        raise FileTooLarge(
            "Текст CSV превышает допустимый размер."
        )

    if "\x00" in decoded:
        raise InvalidFile(
            "CSV содержит недопустимые символы."
        )

    return decoded, warnings


def _read_rows(
    decoded: str,
    limits: ExtractLimits,
) -> tuple[list[str], list[tuple[int, list[str]]]]:
    sample = decoded[:8192]

    try:
        dialect = csv.Sniffer().sniff(
            sample,
            delimiters=",;\t|",
        )
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","

        first_line = next(
            (
                line for line in decoded.splitlines()
                if line.strip()
            ),
            "",
        )

        try:
            delimiter = csv.Sniffer().sniff(
                first_line,
                delimiters=",;\t|",
            ).delimiter
        except csv.Error:
            pass

    reader = csv.reader(
        io.StringIO(decoded, newline=""),
        delimiter=delimiter,
        quotechar='"',
        strict=True,
    )

    header = None
    rows = []

    try:
        for row in reader:
            if any(cell.strip() for cell in row):
                header = row
                break

        if header is None:
            raise InvalidFile(
                "В CSV отсутствует заголовок."
            )

        normalized = [name.strip() for name in header]

        if not all(normalized):
            raise InvalidFile(
                "CSV содержит пустые названия колонок."
            )

        if len(set(normalized)) != len(normalized):
            raise InvalidFile(
                "CSV содержит повторяющиеся названия колонок."
            )

        for row_number, row in enumerate(reader, start=1):
            if not any(cell.strip() for cell in row):
                continue

            if len(rows) >= limits.max_csv_rows:
                raise ExtractionLimitExceeded(
                    "Количество строк CSV превышает лимит."
                )

            rows.append((row_number, row))

    except csv.Error as exc:
        raise InvalidFile(
            "CSV имеет некорректную структуру."
        ) from exc

    return header, rows


def _get_cell(row: list[str], index: int) -> str:
    if index >= len(row):
        return ""

    return row[index]


def _select_text_column(
    header: list[str],
    rows: list[tuple[int, list[str]]],
    text_column: str | None,
) -> int:
    normalized = [name.strip() for name in header]

    if text_column is not None:
        requested = text_column.strip()

        if requested not in normalized:
            available = ", ".join(normalized)

            raise InvalidFile(
                f"Колонка «{requested}» не найдена. "
                f"Доступные колонки: {available}."
            )

        return normalized.index(requested)

    lowered = [name.lower() for name in normalized]

    for candidate in _TEXT_COLUMNS:
        if candidate in lowered:
            return lowered.index(candidate)

    return max(
        range(len(header)),
        key=lambda index: sum(
            len(_get_cell(row, index))
            for _, row in rows
            if _get_cell(row, index).strip()
        ),
    )


def _parse_text(
    header: list[str],
    rows: list[tuple[int, list[str]]],
    text_column: str | None,
    warnings: list[str],
) -> ParsedCsv:
    index = _select_text_column(
        header,
        rows,
        text_column,
    )

    records = tuple(
        CsvRecord(
            row_number=row_number,
            email_text=_get_cell(row, index),
            features=None,
        )
        for row_number, row in rows
    )

    return ParsedCsv(
        records=records,
        mode="text",
        text_column=header[index],
        warnings=tuple(warnings),
    )


def _parse_features(
    header: list[str],
    rows: list[tuple[int, list[str]]],
    warnings: list[str],
) -> ParsedCsv:
    from backend.features import (
        FEATURE_NAMES,
        RATIO_FEATURES,
    )

    columns = {
        name.strip(): index
        for index, name in enumerate(header)
    }

    missing = [
        name for name in FEATURE_NAMES
        if name not in columns
    ]

    if missing:
        raise InvalidFile(
            "Отсутствуют обязательные признаки: "
            + ", ".join(missing)
            + "."
        )

    extra = [
        name for name in columns
        if name not in FEATURE_NAMES
    ]

    if extra:
        warnings.append(
            "Дополнительные колонки проигнорированы: "
            + ", ".join(extra)
            + "."
        )

    records = []

    for row_number, row in rows:
        features = {}

        for name in FEATURE_NAMES:
            raw = _get_cell(
                row,
                columns[name],
            ).strip()

            try:
                value = float(raw)
            except ValueError as exc:
                raise InvalidFile(
                    f"Строка {row_number}, колонка «{name}»: "
                    "ожидалось числовое значение."
                ) from exc

            if (
                not math.isfinite(value)
                or value < 0
                or (name in RATIO_FEATURES and value > 1)
            ):
                raise InvalidFile(
                    f"Строка {row_number}, колонка «{name}»: "
                    "недопустимое значение признака."
                )

            features[name] = value

        records.append(
            CsvRecord(
                row_number=row_number,
                email_text=None,
                features=features,
            )
        )

    return ParsedCsv(
        records=tuple(records),
        mode="features",
        text_column=None,
        warnings=tuple(warnings),
    )


def parse_csv(
    data: bytes,
    *,
    limits: ExtractLimits,
    mode: CsvMode,
    text_column: str | None = None,
) -> ParsedCsv:
    if len(data) > limits.max_bytes:
        raise FileTooLarge(
            "Размер CSV превышает допустимый лимит."
        )

    if mode not in ("text", "features"):
        raise ExtractionFailed(
            "Неизвестный режим обработки CSV."
        )

    decoded, warnings = _decode(data, limits)
    header, rows = _read_rows(decoded, limits)

    if not rows:
        warnings.append(
            "CSV не содержит строк данных."
        )

    if mode == "text":
        return _parse_text(
            header,
            rows,
            text_column,
            warnings,
        )

    return _parse_features(
        header,
        rows,
        warnings,
    )