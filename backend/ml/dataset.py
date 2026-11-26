"""Загрузка, проверка и стратифицированное разбиение таблицы признаков."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

from backend.features import (
    FEATURE_NAMES,
    LABEL_COLUMN,
    NEGATIVE_LABEL,
    POSITIVE_LABEL,
    RATIO_FEATURES,
)

TRAIN_RATIO = 0.7
REMAINDER_TEST_RATIO = 0.5


class DatasetError(ValueError):
    """Таблица признаков не соответствует требованиям обучения."""


@dataclass(frozen=True)
class DatasetSplit:
    """Матрица признаков и бинарные метки одной части выборки."""

    X: pd.DataFrame
    y: np.ndarray


@dataclass(frozen=True)
class Dataset:
    """Проверенные данные и стратифицированные train/val/test части."""

    train: DatasetSplit
    val: DatasetSplit
    test: DatasetSplit
    feature_names: tuple[str, ...]
    label_distribution: dict[str, int]
    sha256: str
    raw_rows: int
    duplicate_rows: int
    rows: int


def load_dataset(path: Path, *, seed: int = 42) -> Dataset:
    """Загружает CSV, удаляет точные дубли признаков и делит данные 70/15/15."""
    path = Path(path)
    try:
        frame = pd.read_csv(path)
    except (OSError, UnicodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise DatasetError(f"не удалось прочитать CSV {path}: {exc}") from exc

    if frame.empty:
        raise DatasetError(f"таблица признаков {path} пуста")

    expected_columns = [*FEATURE_NAMES, LABEL_COLUMN]
    columns = list(frame.columns)
    if columns != expected_columns:
        missing = [name for name in expected_columns if name not in columns]
        extra = [str(name) for name in columns if name not in expected_columns]
        problems: list[str] = []
        if missing:
            problems.append(f"отсутствуют колонки: {', '.join(missing)}")
        if extra:
            problems.append(f"лишние колонки: {', '.join(extra)}")
        if not problems:
            problems.append("колонки расположены не в каноническом порядке")
        raise DatasetError("; ".join(problems))

    try:
        features = frame.loc[:, list(FEATURE_NAMES)].apply(
            pd.to_numeric, errors="raise"
        )
    except (TypeError, ValueError) as exc:
        raise DatasetError(f"признаки должны быть числовыми: {exc}") from exc

    values = features.to_numpy(dtype=float)
    _validate_feature_matrix(values)

    labels = frame[LABEL_COLUMN]
    if labels.isna().any():
        raise DatasetError(f"колонка {LABEL_COLUMN!r} содержит пропуски")
    unknown_labels = sorted(
        str(label) for label in set(labels.tolist()) - {POSITIVE_LABEL, NEGATIVE_LABEL}
    )
    if unknown_labels:
        raise DatasetError(
            f"неизвестные метки в {LABEL_COLUMN!r}: {', '.join(unknown_labels)}"
        )
    y_all = labels.map({POSITIVE_LABEL: 1, NEGATIVE_LABEL: 0}).to_numpy(dtype=np.int8)

    raw_rows = int(len(features))
    combined = features.copy()
    combined[LABEL_COLUMN] = y_all
    deduplicated = combined.drop_duplicates(
        subset=list(FEATURE_NAMES), keep="first"
    ).reset_index(drop=True)
    duplicate_rows = raw_rows - int(len(deduplicated))

    features = deduplicated.loc[:, list(FEATURE_NAMES)].copy()
    y = deduplicated[LABEL_COLUMN].to_numpy(dtype=np.int8)
    rows = int(len(features))

    indices = np.arange(rows)
    try:
        train_indices, remaining_indices = train_test_split(
            indices,
            train_size=TRAIN_RATIO,
            random_state=seed,
            stratify=y,
        )
        val_indices, test_indices = train_test_split(
            remaining_indices,
            test_size=REMAINDER_TEST_RATIO,
            random_state=seed,
            stratify=y[remaining_indices],
        )
    except ValueError as exc:
        raise DatasetError(
            f"не удалось стратифицированно разделить {rows} строк: {exc}"
        ) from exc

    for name, split_indices in (
        ("train", train_indices),
        ("val", val_indices),
        ("test", test_indices),
    ):
        if split_indices.size == 0 or np.unique(y[split_indices]).size != 2:
            raise DatasetError(
                f"часть {name} должна содержать оба класса и быть непустой"
            )

    label_distribution = {
        NEGATIVE_LABEL: int(np.sum(y == 0)),
        POSITIVE_LABEL: int(np.sum(y == 1)),
    }

    try:
        sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise DatasetError(f"не удалось вычислить SHA-256 файла {path}: {exc}") from exc

    return Dataset(
        train=_make_split(features, y, train_indices),
        val=_make_split(features, y, val_indices),
        test=_make_split(features, y, test_indices),
        feature_names=FEATURE_NAMES,
        label_distribution=label_distribution,
        sha256=sha256,
        raw_rows=raw_rows,
        duplicate_rows=duplicate_rows,
        rows=rows,
    )


def _validate_feature_matrix(values: np.ndarray) -> None:
    """Проверяет конечность, неотрицательность и диапазон отношений."""
    if not np.isfinite(values).all():
        row, column = np.argwhere(~np.isfinite(values))[0]
        raise DatasetError(
            f"признак {FEATURE_NAMES[column]} содержит неконечное значение "
            f"в строке {int(row) + 2}"
        )
    if (values < 0.0).any():
        row, column = np.argwhere(values < 0.0)[0]
        raise DatasetError(
            f"признак {FEATURE_NAMES[column]} отрицателен в строке {int(row) + 2}"
        )

    ratio_indices = [
        index for index, name in enumerate(FEATURE_NAMES) if name in RATIO_FEATURES
    ]
    if ratio_indices:
        ratio_values = values[:, ratio_indices]
        if (ratio_values > 1.0).any():
            local_column = int(np.argwhere(ratio_values > 1.0)[0][1])
            column = ratio_indices[local_column]
            raise DatasetError(
                f"признак-отношение {FEATURE_NAMES[column]} выходит за [0, 1]"
            )


def _make_split(
    features: pd.DataFrame, y: np.ndarray, indices: np.ndarray
) -> DatasetSplit:
    """Формирует часть выборки с собственным индексом DataFrame."""
    return DatasetSplit(
        X=features.iloc[indices].reset_index(drop=True).copy(),
        y=y[indices].copy(),
    )
