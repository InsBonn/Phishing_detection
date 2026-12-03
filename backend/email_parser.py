"""Преобразование исходного письма или HTML в обычный текст для извлечения признаков."""

from __future__ import annotations

import re
from email import policy
from email.message import Message
from email.parser import Parser
from html import unescape

from bs4 import BeautifulSoup

_HEADER_RE = re.compile(
    r"^(?:from|to|cc|bcc|subject|date|reply-to|message-id|mime-version|"
    r"content-type|content-transfer-encoding|return-path|received):\s",
    re.IGNORECASE | re.MULTILINE,
)
_HTML_RE = re.compile(
    r"<(?:!doctype\s+html|html|head|body|div|p|br|a|table|span|h[1-6])\b",
    re.IGNORECASE,
)
_INLINE_SPACE_RE = re.compile(r"[ \t\f\v]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")
_HEADER_PROBE_CHARS = 8192


class EmailTooLarge(ValueError):
    """Вызывается обработчиками запросов при превышении лимита размера письма."""


def parse_email_text(raw: str) -> str:
    """Возвращает текстовое содержимое письма, HTML или обычного текста.

    MIME-сообщения декодируются стандартной библиотекой.  Предпочтение
    отдаётся частям ``text/plain``; если доступен только HTML, из него
    удаляются скрипты и стили.  Заголовок ``Subject`` включается в результат,
    чтобы сигналы темы письма попадали в экстрактор признаков.  Битые кодировки
    заменяются, а не приводят к ошибке.  Ограничение размера намеренно
    оставлено вызывающей стороне.
    """

    if not isinstance(raw, str):
        raise TypeError(f"исходное письмо должно быть строкой, получено {type(raw).__name__}")
    if not raw.strip():
        return ""

    if _HEADER_RE.search(raw[:_HEADER_PROBE_CHARS]):
        try:
            message = Parser(policy=policy.default).parsestr(raw)
            rendered = _render_message(message)
        except Exception:
            rendered = ""
        if rendered:
            return rendered

    return _render_body(raw)


def _render_message(message: Message) -> str:
    """Собирает тему и текстовое тело MIME-сообщения."""
    plain_parts: list[str] = []
    html_parts: list[str] = []

    for part in message.walk():
        if part.is_multipart():
            continue
        content_type = part.get_content_type()
        if content_type == "text/plain":
            plain_parts.append(_part_text(part))
        elif content_type == "text/html":
            html_parts.append(_part_text(part))

    plain_text = "\n\n".join(text.strip() for text in plain_parts if text.strip())
    if plain_text:
        body = plain_text
    else:
        body = "\n\n".join(
            _html_to_text(text) for text in html_parts if text.strip()
        )

    if not body.strip():
        fallback = _part_text(message) if not message.is_multipart() else ""
        body = _html_to_text(fallback) if fallback.strip() else ""

    sections: list[str] = []
    subject = message.get("Subject")
    if subject:
        sections.append(f"Subject: {_collapse_whitespace(str(subject))}")
    if body.strip():
        sections.append(body)
    return _normalize("\n\n".join(sections))


def _part_text(part: Message) -> str:
    """Декодирует содержимое части, терпимо относясь к битым кодировкам.

    Для не-ASCII текста без transfer-encoding стандартная библиотека уже
    возвращает корректную строку в ``get_payload()``, тогда как
    ``get_payload(decode=True)`` превращает такие символы в escape-последовательности.
    """
    payload = part.get_payload()
    if isinstance(payload, bytes):
        return _decode_bytes(payload, part)
    if not isinstance(payload, str):
        return ""

    transfer_encoding = str(part.get("Content-Transfer-Encoding", "")).lower()
    if transfer_encoding in {"base64", "quoted-printable", "uuencode", "x-uuencode"}:
        decoded = part.get_payload(decode=True)
        if isinstance(decoded, bytes):
            return _decode_bytes(decoded, part)
        return str(decoded) if decoded is not None else ""

    charset = part.get_content_charset()
    if charset and _contains_surrogates(payload):
        try:
            return payload.encode("utf-8", errors="surrogateescape").decode(
                charset, errors="replace"
            )
        except LookupError:
            return payload.encode("utf-8", errors="surrogateescape").decode(
                "utf-8", errors="replace"
            )
    return payload


def _decode_bytes(payload: bytes, part: Message) -> str:
    """Декодирует байты части с указанной или резервной кодировкой."""
    charset = part.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset, errors="replace")
    except LookupError:
        return payload.decode("utf-8", errors="replace")


def _contains_surrogates(text: str) -> bool:
    """Проверяет наличие surrogateescape-символов после разбора MIME."""
    return any("\udc80" <= char <= "\udcff" for char in text)


def _html_to_text(html: str) -> str:
    """Удаляет разметку, скрипты и стили, оставляя видимый текст."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "template"]):
        tag.decompose()
    for br in soup.find_all("br"):
        br.replace_with("\n")
    return _normalize(unescape(soup.get_text("\n")))


def _render_body(raw: str) -> str:
    """Обрабатывает документ без MIME-заголовков как HTML или обычный текст."""
    if _HTML_RE.search(raw):
        return _html_to_text(raw)
    return _normalize(raw)


def _collapse_whitespace(text: str) -> str:
    """Сжимает горизонтальные пробелы в одну строку."""
    return _INLINE_SPACE_RE.sub(" ", text).strip()


def _normalize(text: str) -> str:
    """Нормализует переводы строк, хвостовые пробелы и пустые строки."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    normalized = "\n".join(line.rstrip() for line in normalized.split("\n"))
    normalized = _BLANK_LINES_RE.sub("\n\n", normalized)
    return normalized.strip()
