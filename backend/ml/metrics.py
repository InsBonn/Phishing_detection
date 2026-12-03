"""Метрики бинарной классификации и подбор порога решения."""

from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
)

_F1_TIE_TOLERANCE = 1e-12


def compute_metrics(
    y_true: np.ndarray, y_score: np.ndarray, threshold: float
) -> dict[str, Any]:
    """Считает метрики качества при заданном пороге решения."""
    true_labels, scores = _validate_inputs(y_true, y_score)
    threshold_value = _validate_threshold(threshold)
    predicted = (scores >= threshold_value).astype(np.int8)

    matrix = confusion_matrix(true_labels, predicted, labels=[0, 1])
    tn, fp, fn, tp = (int(value) for value in matrix.ravel())

    return {
        "threshold": threshold_value,
        "accuracy": float(accuracy_score(true_labels, predicted)),
        "precision": float(
            precision_score(true_labels, predicted, zero_division=0)
        ),
        "recall": float(recall_score(true_labels, predicted, zero_division=0)),
        "f1": float(f1_score(true_labels, predicted, zero_division=0)),
        "roc_auc": _safe_auc(roc_auc_score, true_labels, scores),
        "pr_auc": _safe_auc(average_precision_score, true_labels, scores),
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
    }


def tune_threshold(y_true: np.ndarray, y_score: np.ndarray) -> float:
    """Подбирает порог с максимальным F1; при равенстве выбирается больший порог."""
    true_labels, scores = _validate_inputs(y_true, y_score)
    if np.unique(true_labels).size != 2:
        raise ValueError("для подбора порога нужны оба класса меток")

    precision, recall, thresholds = precision_recall_curve(true_labels, scores)
    if thresholds.size == 0:
        return 0.5

    denominator = precision[:-1] + recall[:-1]
    f1_values = np.divide(
        2.0 * precision[:-1] * recall[:-1],
        denominator,
        out=np.zeros_like(denominator, dtype=float),
        where=denominator > 0.0,
    )

    best_index = 0
    best_f1 = float(f1_values[0])
    for index in range(1, thresholds.size):
        candidate_f1 = float(f1_values[index])
        if candidate_f1 > best_f1 + _F1_TIE_TOLERANCE or (
            abs(candidate_f1 - best_f1) <= _F1_TIE_TOLERANCE
            and thresholds[index] > thresholds[best_index]
        ):
            best_index = index
            best_f1 = candidate_f1
    return float(thresholds[best_index])


def _validate_inputs(
    y_true: np.ndarray, y_score: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Проверяет согласованность меток и вероятностей."""
    true_labels = np.asarray(y_true)
    scores = np.asarray(y_score, dtype=float)
    if true_labels.ndim != 1 or scores.ndim != 1:
        raise ValueError("метки и вероятности должны быть одномерными")
    if true_labels.size != scores.size:
        raise ValueError("число меток и вероятностей должно совпадать")
    if true_labels.size == 0:
        raise ValueError("метрики не определены для пустой выборки")
    if not np.all(np.isin(true_labels, (0, 1))):
        raise ValueError("метки должны принимать значения 0 или 1")
    if not np.isfinite(scores).all():
        raise ValueError("вероятности должны быть конечными")
    if (scores < 0.0).any() or (scores > 1.0).any():
        raise ValueError("вероятности должны лежать в [0, 1]")
    return true_labels.astype(np.int8), scores


def _validate_threshold(threshold: float) -> float:
    """Проверяет допустимость порога решения."""
    if isinstance(threshold, bool):
        raise ValueError("порог должен быть числом")
    value = float(threshold)
    if not np.isfinite(value) or not 0.0 <= value <= 1.0:
        raise ValueError(f"порог должен лежать в [0, 1], получено {value!r}")
    return value


def _safe_auc(metric: Any, y_true: np.ndarray, y_score: np.ndarray) -> float | None:
    """Возвращает AUC или None, если метрика не определена для выборки."""
    try:
        return float(metric(y_true, y_score))
    except ValueError:
        return None
