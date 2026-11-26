"""Запуск сервиса PhishNet через uvicorn."""

from __future__ import annotations

import os

import uvicorn

from backend.api import create_app
from backend.config import Settings


def _env_port(default: int = 8000) -> int:
    """Возвращает порт из окружения с проверкой диапазона."""
    raw = os.environ.get("PHISHNET_PORT", str(default)).strip()
    try:
        port = int(raw)
    except ValueError as exc:
        raise SystemExit(
            f"Переменная окружения PHISHNET_PORT должна быть целым числом, получено: {raw!r}."
        ) from exc
    if not 1 <= port <= 65_535:
        raise SystemExit(f"Порт {port} вне допустимого диапазона 1..65535.")
    return port


def main() -> None:
    """Запускает ASGI-сервер с настройками из окружения."""
    settings = Settings.from_env()
    host = os.environ.get("PHISHNET_HOST", "127.0.0.1").strip() or "127.0.0.1"
    uvicorn.run(
        create_app(settings),
        host=host,
        port=_env_port(),
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
