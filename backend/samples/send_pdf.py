"""Отправка одного или нескольких PDF-файлов в POST /check/pdf."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

import httpx

DEFAULT_BASE_URL = "http://127.0.0.1:8000"


def main(argv: Sequence[str] | None = None) -> int:
    """Читает PDF-файлы, отправляет их в /check/pdf и печатает JSON-ответ."""
    parser = argparse.ArgumentParser(
        description="Отправить PDF-файлы в /check/pdf (текстовый слой или OCR)."
    )
    parser.add_argument(
        "paths",
        nargs="+",
        type=Path,
        help="Один или несколько PDF-файлов.",
    )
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
    parser.add_argument(
        "--force-ocr",
        action="store_true",
        help="Распознавать OCR все страницы, даже если есть текстовый слой.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=180.0,
        help="Таймаут HTTP, секунды.",
    )
    args = parser.parse_args(argv)

    if not 1 <= args.top_k <= 20:
        parser.error("--top-k должен быть в диапазоне 1..20")

    files: list[tuple[str, tuple[str, bytes, str]]] = []
    for path in args.paths:
        if not path.is_file():
            parser.error(f"Файл не найден: {path}")
        try:
            payload = path.read_bytes()
        except OSError as exc:
            print(f"Не удалось прочитать файл {path}: {exc}", file=sys.stderr)
            return 2
        files.append(("files", (path.name, payload, "application/pdf")))

    form = {
        "include_explanation": "false" if args.no_explanation else "true",
        "top_k": str(args.top_k),
        "force_ocr": "true" if args.force_ocr else "false",
    }

    try:
        response = httpx.post(
            f"{args.base_url.rstrip('/')}/check/pdf",
            files=files,
            data=form,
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
