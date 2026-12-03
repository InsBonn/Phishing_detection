"""Отправка одного .eml или текстового файла в POST /check."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

import httpx

DEFAULT_BASE_URL = "http://127.0.0.1:8000"


def main(argv: Sequence[str] | None = None) -> int:
    """Читает файл письма и отправляет его в /check как email_text."""
    parser = argparse.ArgumentParser(
        description="Отправить .eml или текстовый файл письма в /check."
    )
    parser.add_argument("path", type=Path, help="Путь к .eml или текстовому файлу.")
    parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help="Адрес запущенного сервиса.",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=5,
        help="Сколько объяснений вернуть, 1..20.",
    )
    parser.add_argument(
        "--no-explanation",
        action="store_true",
        help="Не запрашивать объяснение признаков.",
    )
    parser.add_argument("--timeout", type=float, default=30.0, help="Таймаут HTTP, секунды.")
    args = parser.parse_args(argv)

    if not 1 <= args.top_k <= 20:
        parser.error("--top-k должен быть в диапазоне 1..20")
    if not args.path.is_file():
        parser.error(f"Файл не найден: {args.path}")

    try:
        raw = args.path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"Не удалось прочитать файл: {exc}", file=sys.stderr)
        return 2

    payload = {
        "email_text": raw,
        "include_explanation": not args.no_explanation,
        "top_k": args.top_k,
    }

    try:
        response = httpx.post(
            f"{args.base_url.rstrip('/')}/check",
            json=payload,
            timeout=args.timeout,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        print(
            f"HTTP {exc.response.status_code}: {exc.response.text}",
            file=sys.stderr,
        )
        return 2
    except httpx.HTTPError as exc:
        print(f"Ошибка HTTP: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(response.json(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
