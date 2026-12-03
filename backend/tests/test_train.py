"""Тесты синтетического обучения, артефактов и отчётных файлов."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from sklearn import __version__ as sklearn_version

from backend.features import FEATURE_NAMES, LABEL_COLUMN, NEGATIVE_LABEL, POSITIVE_LABEL
from backend.ml.train import train
from backend.model_store import ModelBundle

METRIC_KEYS = {
    "threshold",
    "accuracy",
    "precision",
    "recall",
    "f1",
    "roc_auc",
    "pr_auc",
    "confusion_matrix",
}
REQUIRED_METADATA_KEYS = {
    "model_name",
    "model_version",
    "trained_at",
    "dataset_sha256",
    "dataset_rows",
    "raw_rows",
    "duplicate_rows",
    "rows_after_dedup",
    "feature_count",
    "label_distribution",
    "splits",
    "seed",
    "candidates",
    "selected",
    "threshold",
    "test_metrics",
    "test_metrics_at_0_5",
    "sklearn_version",
    "python_version",
}


def _write_synthetic_csv(path: Path, *, rows: int = 180, duplicates: int = 5) -> None:
    rng = np.random.default_rng(11)
    positive_rows = rows // 2
    features = rng.uniform(0.0, 1.0, size=(rows, len(FEATURE_NAMES)))
    features[:positive_rows, 0] += 2.0
    features[:positive_rows, 1] += 1.0
    labels = [POSITIVE_LABEL] * positive_rows + [NEGATIVE_LABEL] * (
        rows - positive_rows
    )

    frame = pd.DataFrame(features, columns=list(FEATURE_NAMES))
    frame[LABEL_COLUMN] = labels
    frame = pd.concat([frame, frame.iloc[:duplicates]], ignore_index=True)
    frame.to_csv(path, index=False)


@pytest.fixture(scope="module")
def trained_artifacts(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, Path, dict[str, Any]]:
    root = tmp_path_factory.mktemp("training")
    csv_path = root / "features.csv"
    _write_synthetic_csv(csv_path)
    output_dir = root / "models"
    report = train(csv_path, output_dir, seed=123)
    return csv_path, output_dir, report


def test_train_creates_loadable_artifacts(
    trained_artifacts: tuple[Path, Path, dict[str, Any]],
) -> None:
    _, output_dir, report = trained_artifacts
    artifact_path = output_dir / "phishing_model.joblib"
    metrics_json_path = output_dir / "metrics.json"
    metrics_md_path = output_dir / "metrics.md"
    assert artifact_path.is_file(), "пакет модели не создан"
    assert metrics_json_path.is_file(), "metrics.json не создан"
    assert metrics_md_path.is_file(), "metrics.md не создан"
    assert artifact_path.stat().st_size < 5 * 1024 * 1024

    bundle = ModelBundle.load(artifact_path)
    metadata = bundle.metadata
    assert REQUIRED_METADATA_KEYS <= set(metadata), "в metadata не хватает полей"
    assert metadata["raw_rows"] == 185
    assert metadata["duplicate_rows"] == 5
    assert metadata["rows_after_dedup"] == 180
    assert metadata["dataset_rows"] == 180
    assert metadata["feature_count"] == len(FEATURE_NAMES)
    assert sum(metadata["splits"][name] for name in ("train", "val", "test")) == 180
    assert metadata["selected"] == report["selected"]
    assert metadata["selected"] in metadata["candidates"]
    assert metadata["sklearn_version"] == sklearn_version
    assert metadata["seed"] == 123

    for name, candidate in metadata["candidates"].items():
        assert METRIC_KEYS <= set(candidate["val_metrics_at_0_5"]), (
            f"у кандидата {name} не хватает метрик"
        )
    assert METRIC_KEYS <= set(metadata["test_metrics"])
    assert METRIC_KEYS <= set(metadata["test_metrics_at_0_5"])

    json_report = json.loads(metrics_json_path.read_text(encoding="utf-8"))
    assert json_report["selected"] == metadata["selected"]
    assert json_report["artifact"]["bytes"] == artifact_path.stat().st_size
    assert json_report["test_metrics"]["threshold"] == pytest.approx(
        metadata["threshold"]
    )

    markdown = metrics_md_path.read_text(encoding="utf-8")
    assert "## Сравнение кандидатов" in markdown
    assert "## Итоговые метрики" in markdown


def test_trained_bundle_predicts_canonical_input(
    trained_artifacts: tuple[Path, Path, dict[str, Any]],
) -> None:
    _, output_dir, _ = trained_artifacts
    bundle = ModelBundle.load(output_dir / "phishing_model.joblib")
    prediction = bundle.check({name: 0.0 for name in FEATURE_NAMES})
    assert prediction.verdict in {"phishing", "safe"}
    assert 0.0 <= prediction.probability <= 1.0
    assert prediction.is_phishing == (prediction.probability >= bundle.threshold)

    explained = bundle.check(
        {name: 0.0 for name in FEATURE_NAMES}, explain=True, top_k=5
    )
    assert len(explained.contributions) == 5
