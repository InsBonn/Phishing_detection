"""Сквозная проверка HTTP-слоя на реальном датасете через запущенный сервис."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path

import httpx
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.features import FEATURE_NAMES
from backend.ml.dataset import load_dataset
from backend.ml.metrics import compute_metrics

DEFAULT_FEATURES = PROJECT_ROOT / "data" / "processed" / "emails_features.csv"
DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_LIMIT = 500
MAX_BATCH_SIZE = 500


def _load_rows(
    path: Path, limit: int | None, seed: int
) -> tuple[list[dict[str, float]], np.ndarray]:
    """Берёт отложенную тестовую выборку, не участвовавшую в обучении."""
    dataset = load_dataset(path, seed=seed)
    frame = dataset.test.X.reset_index(drop=True)
    labels = np.asarray(dataset.test.y, dtype=np.int8)

    if limit is not None and limit < len(frame):
        rng = np.random.default_rng(seed)
        indices = rng.choice(len(frame), size=limit, replace=False)
        frame = frame.iloc[indices].reset_index(drop=True)
        labels = labels[indices]

    rows = [
        {name: float(row[name]) for name in FEATURE_NAMES}
        for _, row in frame.iterrows()
    ]
    return rows, labels


def _chunks(items: Sequence[dict[str, float]], size: int) -> Iterator[Sequence[dict[str, float]]]:
    """Делит список на части не больше размера пакета API."""
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _print_metrics(metrics: dict[str, object], total: int) -> None:
    """Печатает итоговые метрики в виде таблицы."""
    matrix = metrics["confusion_matrix"]
    assert isinstance(matrix, dict)
    print("Метрики на отложенной тестовой выборке")
    print(f"Проверено писем: {total}")
    print(f"Порог API: {metrics['threshold']:.4f}")
    print(f"Accuracy:   {metrics['accuracy']:.4f}")
    print(f"Precision:  {metrics['precision']:.4f}")
    print(f"Recall:     {metrics['recall']:.4f}")
    print(f"F1:         {metrics['f1']:.4f}")
    print(f"ROC-AUC:    {metrics['roc_auc'] if metrics['roc_auc'] is not None else 'n/a'}")
    print(f"PR-AUC:     {metrics['pr_auc'] if metrics['pr_auc'] is not None else 'n/a'}")
    print(
        "Confusion:  "
        f"TN={matrix['tn']} FP={matrix['fp']} "
        f"FN={matrix['fn']} TP={matrix['tp']}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Запускает проверку тестовой выборки через /batch и считает метрики."""
    parser = argparse.ArgumentParser(
        description=(
            "Проверить backend на отложенной тестовой выборке через HTTP API."
        )
    )
    parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help="Адрес запущенного сервиса.",
    )
    parser.add_argument(
        "--features",
        type=Path,
        default=DEFAULT_FEATURES,
        help="CSV с признаками и колонкой Email Type.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help="Сколько строк тестовой выборки проверить; 0 — всю выборку.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=MAX_BATCH_SIZE,
        help=f"Размер пакета, не больше {MAX_BATCH_SIZE}.",
    )
    parser.add_argument("--seed", type=int, default=42, help="Зерно выборки.")
    parser.add_argument("--timeout", type=float, default=120.0, help="Таймаут HTTP, секунды.")
    args = parser.parse_args(argv)

    if args.limit < 0:
        parser.error("--limit не может быть отрицательным")
    if not 1 <= args.batch_size <= MAX_BATCH_SIZE:
        parser.error(f"--batch-size должен быть в диапазоне 1..{MAX_BATCH_SIZE}")
    if not args.features.is_file():
        parser.error(f"Файл признаков не найден: {args.features}")

    limit = None if args.limit == 0 else args.limit
    rows, labels = _load_rows(args.features, limit, args.seed)
    if not rows:
        parser.error("выборка пуста")

    scores: list[float] = []
    expected: list[int] = []
    threshold: float | None = None

    try:
        with httpx.Client(base_url=args.base_url, timeout=args.timeout) as client:
            health = client.get("/health")
            health.raise_for_status()
            if not health.json().get("ready"):
                print("Сервис не готов: модель не загружена.", file=sys.stderr)
                return 2

            status = client.get("/status")
            status.raise_for_status()
            threshold_value = status.json().get("threshold")
            if threshold_value is None:
                print("В /status отсутствует threshold.", file=sys.stderr)
                return 2
            threshold = float(threshold_value)

            offset = 0
            for chunk in _chunks(rows, args.batch_size):
                payload = {
                    "items": [
                        {"features": row, "include_explanation": False}
                        for row in chunk
                    ]
                }
                response = client.post("/batch", json=payload)
                response.raise_for_status()
                results = response.json()["results"]
                if len(results) != len(chunk):
                    print("API вернул неверное число результатов.", file=sys.stderr)
                    return 2
                scores.extend(float(result["score"]) for result in results)
                expected.extend(
                    int(label)
                    for label in labels[offset : offset + len(chunk)]
                )
                offset += len(chunk)
    except httpx.HTTPStatusError as exc:
        print(
            f"HTTP {exc.response.status_code}: {exc.response.text}",
            file=sys.stderr,
        )
        return 2
    except httpx.HTTPError as exc:
        print(f"Ошибка HTTP: {exc}", file=sys.stderr)
        return 2

    if threshold is None:
        print("Не удалось получить порог модели.", file=sys.stderr)
        return 2
    if len(scores) != len(labels):
        print(
            f"Число ответов {len(scores)} не совпадает с числом строк {len(labels)}.",
            file=sys.stderr,
        )
        return 2

    metrics = compute_metrics(
        np.asarray(expected, dtype=np.int8),
        np.asarray(scores, dtype=float),
        threshold,
    )
    _print_metrics(metrics, len(expected))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
