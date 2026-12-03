"""Загрузка обученной модели, предсказания и объяснения через окклюзию признаков."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from backend.features import FEATURE_NAMES, validate_features

BUNDLE_SCHEMA_VERSION = 1

_REQUIRED_METADATA_KEYS: tuple[str, ...] = (
    "model_name",
    "model_version",
    "trained_at",
    "dataset_sha256",
    "dataset_rows",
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
)


class ModelLoadError(RuntimeError):
    """Файл модели отсутствует или не может быть десериализован."""


class FeatureContractError(RuntimeError):
    """Содержимое пакета модели не соответствует контракту признаков."""


@dataclass(frozen=True)
class FeatureContribution:
    """Вклад одного признака в вероятность фишинга."""

    name: str
    value: float
    baseline: float
    contribution: float
    direction: str


@dataclass(frozen=True)
class Prediction:
    """Результат проверки одного письма или вектора признаков."""

    probability: float
    is_phishing: bool
    verdict: str
    threshold: float
    contributions: tuple[FeatureContribution, ...]


@dataclass(frozen=True)
class ModelBundle:
    """Загруженный пакет модели с порогом и базовыми значениями признаков."""

    feature_names: tuple[str, ...]
    threshold: float
    metadata: dict[str, Any]
    model: Any
    baseline: tuple[float, ...]

    @classmethod
    def load(cls, path: Path) -> "ModelBundle":
        """Загружает и валидирует пакет модели из joblib-файла."""
        path = Path(path)
        try:
            payload = joblib.load(path)
        except Exception as exc:
            raise ModelLoadError(
                f"не удалось загрузить пакет модели из {path}: {exc}"
            ) from exc

        if not isinstance(payload, Mapping):
            raise FeatureContractError("пакет модели должен быть словарём")
        if payload.get("schema_version") != BUNDLE_SCHEMA_VERSION or isinstance(
            payload.get("schema_version"), bool
        ):
            raise ModelLoadError(
                "неподдерживаемая версия схемы пакета модели: "
                f"{payload.get('schema_version')!r}"
            )

        feature_names = payload.get("feature_names")
        if not isinstance(feature_names, (list, tuple)):
            raise FeatureContractError("feature_names в пакете модели должен быть списком")
        normalized_names = tuple(str(name) for name in feature_names)
        if normalized_names != FEATURE_NAMES:
            raise FeatureContractError(
                "порядок или состав feature_names в пакете модели не совпадает "
                "с каноническим контрактом"
            )

        threshold = _validated_threshold(payload.get("threshold"))
        baseline = _validated_baseline(payload.get("baseline"))
        metadata = payload.get("metadata")
        if not isinstance(metadata, Mapping):
            raise FeatureContractError("metadata в пакете модели должен быть словарём")
        metadata_dict = dict(metadata)
        _validate_metadata(metadata_dict, threshold)
        _validate_model(payload.get("model"))

        return cls(
            feature_names=normalized_names,
            threshold=threshold,
            metadata=metadata_dict,
            model=payload.get("model"),
            baseline=baseline,
        )

    def check(
        self,
        features: Mapping[str, float],
        *,
        explain: bool = False,
        top_k: int = 5,
    ) -> Prediction:
        """Проверяет один вектор признаков и при необходимости строит объяснение."""
        row = validate_features(features, strict=True)
        values = np.array([row[name] for name in self.feature_names], dtype=float)
        base_probability = float(
            self._positive_probability(self._frame_from_matrix(values.reshape(1, -1)))[0]
        )
        contributions = (
            self._top_contributions(base_probability, values, self._occlude(values), top_k)
            if explain
            else ()
        )
        return self._prediction(base_probability, contributions)

    def check_many(
        self,
        rows: Sequence[Mapping[str, float]],
        *,
        explain: bool = False,
        top_k: int = 5,
    ) -> list[Prediction]:
        """Проверяет пакет векторов признаков, сохраняя порядок строк."""
        if not rows:
            return []

        validated = [validate_features(row, strict=True) for row in rows]
        matrix = np.array(
            [[row[name] for name in self.feature_names] for row in validated],
            dtype=float,
        )
        probabilities = self._positive_probability(self._frame_from_matrix(matrix))

        if not explain:
            return [self._prediction(float(probability), ()) for probability in probabilities]

        self._check_top_k(top_k)
        count = len(validated)
        feature_count = len(self.feature_names)
        augmented = np.repeat(matrix, feature_count, axis=0)
        augmented[
            np.arange(count * feature_count),
            np.tile(np.arange(feature_count), count),
        ] = np.tile(np.asarray(self.baseline, dtype=float), count)
        occluded = self._positive_probability(
            self._frame_from_matrix(augmented)
        ).reshape(count, feature_count)

        results: list[Prediction] = []
        for index, probability in enumerate(probabilities):
            contributions = self._top_contributions(
                float(probability), matrix[index], occluded[index], top_k
            )
            results.append(self._prediction(float(probability), contributions))
        return results

    def _prediction(
        self,
        probability: float,
        contributions: tuple[FeatureContribution, ...],
    ) -> Prediction:
        """Собирает объект предсказания по вероятности фишинга."""
        is_phishing = probability >= self.threshold
        return Prediction(
            probability=probability,
            is_phishing=is_phishing,
            verdict="phishing" if is_phishing else "safe",
            threshold=self.threshold,
            contributions=contributions,
        )

    def _frame_from_matrix(self, matrix: np.ndarray) -> pd.DataFrame:
        """Создаёт DataFrame с точным порядком колонок, ожидаемым моделью."""
        return pd.DataFrame(matrix, columns=list(self.feature_names), dtype=float)

    def _positive_probability(self, frame: pd.DataFrame) -> np.ndarray:
        """Возвращает вероятность класса 1 для каждой строки."""
        probabilities = np.asarray(self.model.predict_proba(frame), dtype=float)
        if probabilities.ndim != 2 or probabilities.shape != (len(frame), 2):
            raise FeatureContractError(
                "модель должна возвращать predict_proba формы (n_samples, 2)"
            )
        classes = np.asarray(self.model.classes_)
        positive = np.flatnonzero(classes == 1)
        if positive.size != 1:
            raise FeatureContractError("модель должна содержать ровно один класс 1")
        return probabilities[:, int(positive[0])]

    def _occlude(self, values: np.ndarray) -> np.ndarray:
        """Считает вероятности при замене каждого признака на тренировочную медиану."""
        feature_count = len(self.feature_names)
        occluded_matrix = np.tile(values, (feature_count, 1))
        occluded_matrix[np.arange(feature_count), np.arange(feature_count)] = np.asarray(
            self.baseline, dtype=float
        )
        return self._positive_probability(self._frame_from_matrix(occluded_matrix))

    def _top_contributions(
        self,
        base_probability: float,
        values: np.ndarray,
        occluded_probabilities: np.ndarray,
        top_k: int,
    ) -> tuple[FeatureContribution, ...]:
        """Ранжирует признаки по абсолютному вкладу окклюзии."""
        self._check_top_k(top_k)
        contributions: list[tuple[int, FeatureContribution]] = []
        for index, name in enumerate(self.feature_names):
            contribution = base_probability - float(occluded_probabilities[index])
            contributions.append(
                (
                    index,
                    FeatureContribution(
                        name=name,
                        value=float(values[index]),
                        baseline=float(self.baseline[index]),
                        contribution=contribution,
                        direction=(
                            "increases_phishing_risk"
                            if contribution > 0.0
                            else "decreases_phishing_risk"
                        ),
                    ),
                )
            )
        ordered = sorted(contributions, key=lambda item: (-abs(item[1].contribution), item[0]))
        return tuple(item for _, item in ordered[:top_k])

    @staticmethod
    def _check_top_k(top_k: int) -> None:
        """Проверяет допустимое число объясняемых признаков."""
        if (
            isinstance(top_k, bool)
            or not isinstance(top_k, int)
            or not 1 <= top_k <= len(FEATURE_NAMES)
        ):
            raise ValueError(
                f"top_k должен быть целым числом от 1 до {len(FEATURE_NAMES)}"
            )


def _validated_threshold(value: Any) -> float:
    """Проверяет порог решения в пакете модели."""
    if isinstance(value, bool):
        raise FeatureContractError("threshold должен быть числом")
    try:
        threshold = float(value)
    except (TypeError, ValueError) as exc:
        raise FeatureContractError("threshold должен быть числом") from exc
    if not math.isfinite(threshold) or not 0.0 <= threshold <= 1.0:
        raise FeatureContractError(
            f"threshold должен лежать в [0, 1], получено {threshold!r}"
        )
    return threshold


def _validated_baseline(value: Any) -> tuple[float, ...]:
    """Проверяет базовые медианные значения признаков."""
    if not isinstance(value, (list, tuple, np.ndarray)):
        raise FeatureContractError("baseline должен быть последовательностью чисел")
    baseline_values = list(value)
    if len(baseline_values) != len(FEATURE_NAMES):
        raise FeatureContractError(
            f"baseline должен содержать {len(FEATURE_NAMES)} значений, "
            f"получено {len(baseline_values)}"
        )
    validated = validate_features(
        dict(zip(FEATURE_NAMES, baseline_values, strict=True)), strict=True
    )
    return tuple(validated[name] for name in FEATURE_NAMES)


def _validate_model(model: Any) -> None:
    """Проверяет, что объект модели поддерживает требуемые методы и классы."""
    if model is None:
        raise FeatureContractError("в пакете модели отсутствует объект model")
    if not callable(getattr(model, "predict_proba", None)):
        raise FeatureContractError("модель должна поддерживать predict_proba")
    classes = np.asarray(getattr(model, "classes_", []))
    if classes.ndim != 1 or classes.size != 2 or sorted(classes.tolist()) != [0, 1]:
        raise FeatureContractError("модель должна быть бинарной с классами [0, 1]")


def _validate_metadata(metadata: Mapping[str, Any], threshold: float) -> None:
    """Проверяет обязательные поля метаданных пакета модели."""
    missing = [key for key in _REQUIRED_METADATA_KEYS if key not in metadata]
    if missing:
        raise FeatureContractError(
            f"в metadata отсутствуют обязательные поля: {', '.join(missing)}"
        )
    if metadata["feature_count"] != len(FEATURE_NAMES):
        raise FeatureContractError(
            f"feature_count в metadata должен быть {len(FEATURE_NAMES)}"
        )
    metadata_threshold = _validated_threshold(metadata["threshold"])
    if not math.isclose(metadata_threshold, threshold, rel_tol=1e-9, abs_tol=1e-12):
        raise FeatureContractError(
            "threshold в metadata не совпадает с threshold пакета модели"
        )
    candidates = metadata["candidates"]
    if not isinstance(candidates, Mapping) or metadata["selected"] not in candidates:
        raise FeatureContractError(
            "selected в metadata должен присутствовать среди candidates"
        )
