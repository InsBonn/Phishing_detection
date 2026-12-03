"""Тесты загрузки пакета модели, предсказаний и объяснений окклюзией."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import LogisticRegression

from backend.features import FEATURE_NAMES, FeatureError
from backend.model_store import (
    BUNDLE_SCHEMA_VERSION,
    FeatureContractError,
    ModelBundle,
    ModelLoadError,
)


def _metadata() -> dict[str, Any]:
    return {
        "model_name": "logistic_regression",
        "model_version": "test-1.0",
        "trained_at": "2026-01-01T00:00:00Z",
        "dataset_sha256": "0" * 64,
        "dataset_rows": 80,
        "feature_count": len(FEATURE_NAMES),
        "label_distribution": {"Safe Email": 40, "Phishing Email": 40},
        "splits": {"train": 56, "val": 12, "test": 12},
        "seed": 42,
        "candidates": {"logistic_regression": {"val_metrics_at_0_5": {}}},
        "selected": "logistic_regression",
        "threshold": 0.5,
        "test_metrics": {},
        "test_metrics_at_0_5": {},
        "sklearn_version": "1.7.2",
        "python_version": "3.10.22",
    }


def _write_bundle(
    path: Path,
    *,
    feature_names: tuple[str, ...] = FEATURE_NAMES,
    schema_version: object = BUNDLE_SCHEMA_VERSION,
    metadata: dict[str, Any] | None = None,
    baseline: list[float] | None = None,
    model: Any | None = None,
) -> Path:
    rng = np.random.default_rng(7)
    features = rng.uniform(0.0, 1.0, size=(80, len(FEATURE_NAMES)))
    labels = (features[:, 0] + features[:, 1] > 1.0).astype(int)
    labels[0], labels[1] = 0, 1
    frame = pd.DataFrame(features, columns=list(FEATURE_NAMES))

    if model is None:
        model = LogisticRegression(max_iter=1000, random_state=0).fit(frame, labels)
    if baseline is None:
        baseline = np.median(features, axis=0).tolist()

    bundle = {
        "schema_version": schema_version,
        "model": model,
        "feature_names": list(feature_names),
        "threshold": 0.5,
        "baseline": baseline,
        "metadata": _metadata() if metadata is None else metadata,
    }
    joblib.dump(bundle, path)
    return path


def _row_value(offset: float) -> dict[str, float]:
    return {
        name: float((index % 3) / 3.0 + offset)
        for index, name in enumerate(FEATURE_NAMES)
    }


def test_bundle_roundtrip(tmp_path: Path) -> None:
    path = _write_bundle(tmp_path / "model.joblib")
    bundle = ModelBundle.load(path)

    assert bundle.feature_names == FEATURE_NAMES, "порядок признаков не сохранился"
    assert bundle.threshold == pytest.approx(0.5)
    assert bundle.metadata["selected"] == "logistic_regression"
    assert len(bundle.baseline) == len(FEATURE_NAMES)


def test_check_uses_canonical_feature_order(tmp_path: Path) -> None:
    bundle = ModelBundle.load(_write_bundle(tmp_path / "model.joblib"))
    values = _row_value(0.0)
    reversed_values = dict(reversed(list(values.items())))

    canonical = bundle.check(values, explain=False)
    reordered = bundle.check(reversed_values, explain=False)

    assert canonical.probability == pytest.approx(reordered.probability)
    assert canonical.contributions == (), "без explain вклады не должны строиться"
    assert canonical.is_phishing == (canonical.probability >= canonical.threshold)
    assert canonical.verdict == (
        "phishing" if canonical.is_phishing else "safe"
    )


def test_explanation_matches_occlusion_delta(tmp_path: Path) -> None:
    bundle = ModelBundle.load(_write_bundle(tmp_path / "model.joblib"))
    features = _row_value(0.0)
    prediction = bundle.check(
        features, explain=True, top_k=len(FEATURE_NAMES)
    )

    frame = pd.DataFrame(
        [[features[name] for name in FEATURE_NAMES]], columns=list(FEATURE_NAMES)
    )
    base_probability = float(bundle.model.predict_proba(frame)[0, 1])

    assert len(prediction.contributions) == len(FEATURE_NAMES)
    assert len({item.name for item in prediction.contributions}) == len(FEATURE_NAMES)
    magnitudes = [abs(item.contribution) for item in prediction.contributions]
    assert magnitudes == sorted(magnitudes, reverse=True), "вклады не отсортированы"

    for item in prediction.contributions:
        replaced = dict(features)
        replaced[item.name] = item.baseline
        replaced_frame = pd.DataFrame(
            [[replaced[name] for name in FEATURE_NAMES]],
            columns=list(FEATURE_NAMES),
        )
        occluded_probability = float(
            bundle.model.predict_proba(replaced_frame)[0, 1]
        )
        assert item.value == pytest.approx(features[item.name])
        assert item.baseline == pytest.approx(
            bundle.baseline[FEATURE_NAMES.index(item.name)]
        )
        assert item.contribution == pytest.approx(
            base_probability - occluded_probability, abs=1e-12
        ), f"вклад признака {item.name} неверен"
        assert item.direction == (
            "increases_phishing_risk"
            if item.contribution > 0.0
            else "decreases_phishing_risk"
        )


def test_check_many_matches_single_checks(tmp_path: Path) -> None:
    bundle = ModelBundle.load(_write_bundle(tmp_path / "model.joblib"))
    rows = [_row_value(0.0), _row_value(0.05)]
    batch = bundle.check_many(rows, explain=True, top_k=3)

    assert len(batch) == 2
    for row, batch_prediction in zip(rows, batch, strict=True):
        single = bundle.check(row, explain=True, top_k=3)
        assert batch_prediction.probability == pytest.approx(single.probability)
        assert [item.name for item in batch_prediction.contributions] == [
            item.name for item in single.contributions
        ]
        assert len(batch_prediction.contributions) == 3

    assert bundle.check_many([]) == []


def test_load_rejects_wrong_feature_names(tmp_path: Path) -> None:
    wrong_names = (*FEATURE_NAMES[:-1], "unknown_feature")
    path = _write_bundle(tmp_path / "wrong.joblib", feature_names=wrong_names)
    with pytest.raises(FeatureContractError):
        ModelBundle.load(path)


def test_load_rejects_unsupported_schema_version(tmp_path: Path) -> None:
    path = _write_bundle(tmp_path / "schema.joblib", schema_version=999)
    with pytest.raises(ModelLoadError):
        ModelBundle.load(path)


def test_load_rejects_missing_metadata_fields(tmp_path: Path) -> None:
    metadata = _metadata()
    del metadata["selected"]
    path = _write_bundle(tmp_path / "metadata.joblib", metadata=metadata)
    with pytest.raises(FeatureContractError):
        ModelBundle.load(path)


def test_load_rejects_model_without_probabilities(tmp_path: Path) -> None:
    path = _write_bundle(tmp_path / "no_proba.joblib", model=object())
    with pytest.raises(FeatureContractError):
        ModelBundle.load(path)


def test_missing_file_raises_model_load_error(tmp_path: Path) -> None:
    with pytest.raises(ModelLoadError):
        ModelBundle.load(tmp_path / "missing.joblib")


def test_check_rejects_invalid_features(tmp_path: Path) -> None:
    bundle = ModelBundle.load(_write_bundle(tmp_path / "model.joblib"))
    with pytest.raises(FeatureError):
        bundle.check({name: 0.0 for name in FEATURE_NAMES[:-1]})

    row = {name: 0.0 for name in FEATURE_NAMES}
    row["digit_ratio"] = 1.5
    with pytest.raises(FeatureError):
        bundle.check(row)


def test_check_rejects_invalid_top_k(tmp_path: Path) -> None:
    bundle = ModelBundle.load(_write_bundle(tmp_path / "model.joblib"))
    with pytest.raises(ValueError):
        bundle.check(_row_value(0.0), explain=True, top_k=0)
