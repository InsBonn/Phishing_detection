"""Обучение кандидатов, выбор модели и сохранение производственного пакета."""

from __future__ import annotations

import argparse
import json
import platform
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.base import clone

from backend.features import FEATURE_NAMES
from backend.ml.dataset import Dataset, load_dataset
from backend.ml.metrics import compute_metrics, tune_threshold
from backend.ml.models import build_candidates
from backend.model_store import BUNDLE_SCHEMA_VERSION

DEFAULT_FEATURES_PATH = Path("data/processed/emails_features.csv")
DEFAULT_OUTPUT_DIR = Path("models")
DEFAULT_SEED = 42
MAX_ARTIFACT_BYTES = 5 * 1024 * 1024
_MODEL_FILENAME = "phishing_model.joblib"


def train(
    features_path: Path = DEFAULT_FEATURES_PATH,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    *,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """Обучает всех доступных кандидатов, выбирает лучший и сохраняет артефакты."""
    dataset = load_dataset(features_path, seed=seed)
    candidates = build_candidates(seed=seed)
    candidate_metadata: dict[str, dict[str, Any]] = {}
    val_probabilities: dict[str, np.ndarray] = {}

    print(
        "Данные: "
        f"исходных строк={dataset.raw_rows}, "
        f"дублей={dataset.duplicate_rows}, "
        f"после дедупликации={dataset.rows}, "
        f"train={len(dataset.train.y)}, val={len(dataset.val.y)}, "
        f"test={len(dataset.test.y)}, seed={seed}"
    )
    print(
        f"{'модель':<24} {'val_roc_auc':>12} {'val_pr_auc':>11} "
        f"{'val_f1@0.5':>11} {'val_f1@tuned':>13}"
    )

    for name, candidate in candidates.items():
        candidate.fit(dataset.train.X, dataset.train.y)
        probabilities = _positive_probability(candidate, dataset.val.X)
        val_probabilities[name] = probabilities
        metrics_at_0_5 = compute_metrics(dataset.val.y, probabilities, 0.5)
        tuned_threshold = tune_threshold(dataset.val.y, probabilities)
        tuned_metrics = compute_metrics(
            dataset.val.y, probabilities, tuned_threshold
        )
        candidate_metadata[name] = {
            "val_metrics_at_0_5": metrics_at_0_5,
            "val_metrics_at_tuned_threshold": tuned_metrics,
            "tuned_threshold": tuned_threshold,
        }
        print(
            f"{name:<24} {_format_metric(metrics_at_0_5['roc_auc']):>12} "
            f"{_format_metric(metrics_at_0_5['pr_auc']):>11} "
            f"{metrics_at_0_5['f1']:>11.4f} {tuned_metrics['f1']:>13.4f}"
        )

    selected = _select_candidate(candidate_metadata)
    threshold = float(candidate_metadata[selected]["tuned_threshold"])

    trainval_X = pd.concat(
        [dataset.train.X, dataset.val.X], axis=0, ignore_index=True
    )
    trainval_y = np.concatenate([dataset.train.y, dataset.val.y])
    final_model = clone(candidates[selected])
    final_model.fit(trainval_X, trainval_y)

    baseline = trainval_X.loc[:, list(FEATURE_NAMES)].median().to_numpy(dtype=float)
    test_probabilities = _positive_probability(final_model, dataset.test.X)
    test_metrics = compute_metrics(dataset.test.y, test_probabilities, threshold)
    test_metrics_at_0_5 = compute_metrics(dataset.test.y, test_probabilities, 0.5)

    metadata = _build_metadata(
        dataset=dataset,
        selected=selected,
        threshold=threshold,
        candidate_metadata=candidate_metadata,
        test_metrics=test_metrics,
        test_metrics_at_0_5=test_metrics_at_0_5,
        seed=seed,
    )

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = output_dir / _MODEL_FILENAME
    bundle = {
        "schema_version": BUNDLE_SCHEMA_VERSION,
        "model": final_model,
        "feature_names": list(FEATURE_NAMES),
        "threshold": threshold,
        "baseline": [float(value) for value in baseline],
        "metadata": metadata,
    }
    joblib.dump(bundle, artifact_path, compress=3)
    artifact_bytes = artifact_path.stat().st_size
    artifact_mb = artifact_bytes / (1024 * 1024)

    report = {
        **metadata,
        "dataset_path": str(features_path),
        "artifact": {
            "path": str(artifact_path),
            "bytes": artifact_bytes,
            "mb": round(artifact_mb, 4),
            "compression": 3,
        },
    }
    metrics_json_path = output_dir / "metrics.json"
    metrics_json_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    metrics_md_path = output_dir / "metrics.md"
    metrics_md_path.write_text(_render_markdown(report), encoding="utf-8")

    print(f"Выбрана модель: {selected}, порог={threshold:.4f}")
    print(
        "Тест: "
        f"accuracy={test_metrics['accuracy']:.4f}, "
        f"precision={test_metrics['precision']:.4f}, "
        f"recall={test_metrics['recall']:.4f}, "
        f"f1={test_metrics['f1']:.4f}, "
        f"roc_auc={_format_metric(test_metrics['roc_auc'])}, "
        f"pr_auc={_format_metric(test_metrics['pr_auc'])}"
    )
    print(f"Артефакт: {artifact_path} ({artifact_mb:.2f} МБ)")
    if artifact_bytes > MAX_ARTIFACT_BYTES:
        print(
            "ВНИМАНИЕ: артефакт превышает 5 МБ даже при compress=3; "
            "требуется пересмотреть ограничения выбранного кандидата."
        )

    return report


def _positive_probability(model: Any, features: pd.DataFrame) -> np.ndarray:
    """Возвращает вероятность класса 1 для каждой строки матрицы признаков."""
    probabilities = np.asarray(model.predict_proba(features), dtype=float)
    classes = np.asarray(model.classes_)
    positive = np.flatnonzero(classes == 1)
    if probabilities.ndim != 2 or probabilities.shape[1] != 2 or positive.size != 1:
        raise RuntimeError("кандидат должен возвращать вероятность бинарного класса 1")
    return probabilities[:, int(positive[0])]


def _select_candidate(candidate_metadata: dict[str, dict[str, Any]]) -> str:
    """Выбирает кандидата по PR-AUC на валидации, при равенстве — по F1."""

    def selection_key(name: str) -> tuple[float, float]:
        metrics = candidate_metadata[name]["val_metrics_at_0_5"]
        pr_auc = metrics["pr_auc"]
        return (
            float("-inf") if pr_auc is None else float(pr_auc),
            float(metrics["f1"]),
        )

    return max(candidate_metadata, key=selection_key)


def _build_metadata(
    *,
    dataset: Dataset,
    selected: str,
    threshold: float,
    candidate_metadata: dict[str, dict[str, Any]],
    test_metrics: dict[str, Any],
    test_metrics_at_0_5: dict[str, Any],
    seed: int,
) -> dict[str, Any]:
    """Формирует обязательные и расширенные метаданные пакета модели."""
    trained_at = (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )
    return {
        "model_name": selected,
        "model_version": "1.0.0",
        "trained_at": trained_at,
        "dataset_sha256": dataset.sha256,
        "dataset_rows": dataset.rows,
        "raw_rows": dataset.raw_rows,
        "duplicate_rows": dataset.duplicate_rows,
        "rows_after_dedup": dataset.rows,
        "feature_count": len(FEATURE_NAMES),
        "label_distribution": dict(dataset.label_distribution),
        "splits": {
            "train": int(len(dataset.train.y)),
            "val": int(len(dataset.val.y)),
            "test": int(len(dataset.test.y)),
            "ratios": {"train": 0.7, "val": 0.15, "test": 0.15},
        },
        "seed": int(seed),
        "candidates": candidate_metadata,
        "selected": selected,
        "threshold": float(threshold),
        "test_metrics": test_metrics,
        "test_metrics_at_0_5": test_metrics_at_0_5,
        "sklearn_version": sklearn.__version__,
        "python_version": platform.python_version(),
    }


def _render_markdown(report: dict[str, Any]) -> str:
    """Формирует отчёт metrics.md на русском языке."""
    splits = report["splits"]
    candidates = report["candidates"]
    tuned = report["test_metrics"]
    default = report["test_metrics_at_0_5"]

    lines = [
        "# Отчёт об обучении модели обнаружения фишинга",
        "",
        f"- Дата обучения (UTC): {report['trained_at']}",
        f"- Исходный CSV: `{report['dataset_path']}`",
        f"- SHA-256 датасета: `{report['dataset_sha256']}`",
        f"- Строк в исходном CSV: {report['raw_rows']}",
        f"- Удалено точных дублей признаков: {report['duplicate_rows']}",
        f"- Строк после дедупликации: {report['rows_after_dedup']}",
        (
            f"- Разбиение: train={splits['train']}, val={splits['val']}, "
            f"test={splits['test']} (стратифицированное, seed={report['seed']})"
        ),
        f"- Выбранная модель: `{report['selected']}`",
        f"- Порог решения: {report['threshold']:.4f}",
        f"- Версия scikit-learn: {report['sklearn_version']}",
        f"- Версия Python: {report['python_version']}",
        (
            f"- Размер артефакта: {report['artifact']['mb']:.2f} МБ "
            f"(compress={report['artifact']['compression']})"
        ),
        "",
        "## Сравнение кандидатов на валидационной выборке",
        "",
        (
            "Выбор модели: максимальный PR-AUC на валидации; при равенстве — "
            "максимальный F1 при пороге 0.5."
        ),
        "",
        "| Модель | ROC-AUC | PR-AUC | F1 при 0.5 | F1 при настроенном пороге | Порог |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]

    for name, data in candidates.items():
        base = data["val_metrics_at_0_5"]
        tuned_candidate = data["val_metrics_at_tuned_threshold"]
        lines.append(
            f"| `{name}` | {_format_metric(base['roc_auc'])} | "
            f"{_format_metric(base['pr_auc'])} | {base['f1']:.4f} | "
            f"{tuned_candidate['f1']:.4f} | {data['tuned_threshold']:.4f} |"
        )

    lines.extend(
        [
            "",
            "## Итоговые метрики на отложенной тестовой выборке",
            "",
            "| Метрика | Порог по умолчанию 0.5 | Настроенный порог |",
            "| --- | ---: | ---: |",
            f"| Порог | {default['threshold']:.4f} | {tuned['threshold']:.4f} |",
            f"| Accuracy | {default['accuracy']:.4f} | {tuned['accuracy']:.4f} |",
            f"| Precision | {default['precision']:.4f} | {tuned['precision']:.4f} |",
            f"| Recall | {default['recall']:.4f} | {tuned['recall']:.4f} |",
            f"| F1 | {default['f1']:.4f} | {tuned['f1']:.4f} |",
            f"| ROC-AUC | {_format_metric(default['roc_auc'])} | "
            f"{_format_metric(tuned['roc_auc'])} |",
            f"| PR-AUC | {_format_metric(default['pr_auc'])} | "
            f"{_format_metric(tuned['pr_auc'])} |",
            (
                f"| Confusion matrix (TN/FP/FN/TP) | "
                f"{_format_confusion(default['confusion_matrix'])} | "
                f"{_format_confusion(tuned['confusion_matrix'])} |"
            ),
            "",
        ]
    )
    return "\n".join(lines)


def _format_metric(value: float | None) -> str:
    """Форматирует числовую метрику для таблиц и консоли."""
    return "n/a" if value is None else f"{value:.4f}"


def _format_confusion(matrix: dict[str, int]) -> str:
    """Форматирует матрицу ошибок как TN/FP/FN/TP."""
    return f"{matrix['tn']}/{matrix['fp']}/{matrix['fn']}/{matrix['tp']}"


def main(argv: Sequence[str] | None = None) -> int:
    """Точка входа CLI обучения."""
    parser = argparse.ArgumentParser(
        description="Обучение и выбор модели обнаружения фишинговых писем."
    )
    parser.add_argument(
        "--features",
        type=Path,
        default=DEFAULT_FEATURES_PATH,
        help="CSV с признаками и колонкой Email Type.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Каталог для пакета модели, metrics.json и metrics.md.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help="Зерно генераторов случайных чисел.",
    )
    args = parser.parse_args(argv)
    train(args.features, args.output, seed=args.seed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
