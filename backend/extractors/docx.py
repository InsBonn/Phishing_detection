from __future__ import annotations

import io
import re
import zipfile
import zlib
import xml.etree.ElementTree as ET
from defusedxml import ElementTree as SafeET
from defusedxml.common import DefusedXmlException

from backend.extractors.base import (
    ExtractLimits,
    ExtractedDocument,
    InvalidFile,
    FileTooLarge,
    ExtractionLimitExceeded,
)


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _read_relationships(root: ET.Element) -> dict[str, str]:
    links = {}

    for element in root:
        link_type = element.get("Type", "")
        link_id = element.get("Id")
        target = element.get("Target")

        if link_type.endswith("/hyperlink") and link_id and target:
            links[link_id] = target

    return links


def _paragraph_text(
    element: ET.Element,
    links: dict[str, str],
) -> str:
    if element.tag == W + "t":
        return element.text or ""

    if element.tag == W + "tab":
        return "\t"

    if element.tag in (W + "br", W + "cr"):
        return "\n"

    text = "".join(
        _paragraph_text(child, links)
        for child in element
    )

    if element.tag == W + "hyperlink":
        target = links.get(element.get(R + "id", ""))

        if target:
            return f"{text} ({target})" if text else target

    return text


def _block_text(
    element: ET.Element,
    links: dict[str, str],
) -> str:
    if element.tag == W + "p":
        return _paragraph_text(element, links)

    if element.tag == W + "tbl":
        rows = []

        for row in element.findall(W + "tr"):
            cells = [
                _block_text(cell, links)
                for cell in row.findall(W + "tc")
            ]

            rows.append("\t".join(cells))

        return "\n".join(rows)

    blocks = [
        _block_text(child, links)
        for child in element
    ]

    return "\n".join(block for block in blocks if block)


def extract(
    data: bytes,
    *,
    limits: ExtractLimits,
) -> ExtractedDocument:
    if len(data) > limits.max_bytes:
        raise FileTooLarge("Размер DOCX превышает лимит.")

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:

            total_size = sum(
                info.file_size
                for info in archive.infolist()
            )

            if total_size > limits.max_docx_uncompressed_bytes:
                raise ExtractionLimitExceeded(
                    "Распакованный DOCX превышает лимит."
                )

            names = archive.namelist()

            if "word/document.xml" not in names:
                raise InvalidFile(
                    "В DOCX отсутствует word/document.xml."
                )

            if any(info.flag_bits & 1 for info in archive.infolist()):
                raise InvalidFile("DOCX зашифрован.")

            read_size = 0

            def read_xml(name: str) -> ET.Element:
                nonlocal read_size

                remaining = (
                    limits.max_docx_uncompressed_bytes - read_size
                )

                with archive.open(name) as part:
                    content = part.read(remaining + 1)

                read_size += len(content)

                if read_size > limits.max_docx_uncompressed_bytes:
                    raise ExtractionLimitExceeded(
                        "Распакованный DOCX превышает лимит."
                    )

                return SafeET.fromstring(content, forbid_dtd=True)

            links = {}

            rels_path = "word/_rels/document.xml.rels"

            if rels_path in names:
                links = _read_relationships(
                    read_xml(rels_path)
                )

            document = read_xml("word/document.xml")
            blocks = [_block_text(document, links)]

            header_footer_names = sorted(
                name for name in names
                if re.fullmatch(
                    r"word/(header|footer)[^/]*\.xml",
                    name,
                )
            )

            seen = set()

            for name in header_footer_names:
                root = read_xml(name)
                text = _block_text(root, {}).strip()

                if text and text not in seen:
                    seen.add(text)
                    blocks.append(text)

            text = "\n\n".join(blocks)

    except (InvalidFile, ExtractionLimitExceeded):
        raise

    except (
        zipfile.BadZipFile,
        ET.ParseError,
        DefusedXmlException,
        OSError,
        ValueError,
        RuntimeError,
        NotImplementedError,
        EOFError,
        zlib.error,
    ) as exc:
        raise InvalidFile(
            "Не удалось разобрать DOCX: файл повреждён "
            "или имеет неподдерживаемую структуру."
        ) from exc

    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text).strip()

    if len(text) > limits.max_chars:
        raise FileTooLarge("Текст DOCX превышает лимит.")

    warnings = () if text else ("Текст DOCX пуст.",)

    return ExtractedDocument(
        text=text,
        format="docx",
        warnings=warnings,
    )
