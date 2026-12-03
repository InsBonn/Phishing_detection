"""Фабрика кандидатов моделей для сравнения на валидационной выборке."""

from __future__ import annotations

from typing import Any

from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    RandomForestClassifier,
)
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import LinearSVC


def build_candidates(*, seed: int = 42) -> dict[str, Any]:
    """Создаёт несмоделированные кандидаты с фиксированным random_state."""
    candidates: dict[str, Any] = {
        "logistic_regression": Pipeline(
            steps=[
                ("scaler", StandardScaler()),
                (
                    "classifier",
                    LogisticRegression(max_iter=2000, random_state=seed),
                ),
            ]
        ),
        "random_forest": RandomForestClassifier(
            n_estimators=250,
            min_samples_leaf=2,
            max_depth=24,
            n_jobs=-1,
            random_state=seed,
        ),
        "hist_gradient_boosting": HistGradientBoostingClassifier(
            max_iter=300,
            learning_rate=0.08,
            random_state=seed,
        ),
        "linear_svc_calibrated": Pipeline(
            steps=[
                ("scaler", StandardScaler()),
                (
                    "classifier",
                    CalibratedClassifierCV(
                        estimator=LinearSVC(max_iter=5000, random_state=seed),
                        cv=3,
                    ),
                ),
            ]
        ),
    }

    try:
        from xgboost import XGBClassifier
    except ImportError:
        return candidates

    candidates["xgboost"] = XGBClassifier(
        n_estimators=300,
        learning_rate=0.08,
        max_depth=6,
        subsample=0.9,
        colsample_bytree=0.9,
        n_jobs=-1,
        random_state=seed,
        eval_metric="logloss",
        tree_method="hist",
    )
    return candidates
