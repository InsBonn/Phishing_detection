"""Канонический контракт признаков фишинговых писем для обучения и инференса."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

FEATURE_NAMES: tuple[str, ...] = (
    "char_count",
    "word_count",
    "line_count",
    "empty_line_count",
    "avg_word_length",
    "unique_word_ratio",
    "digit_count",
    "digit_ratio",
    "uppercase_count",
    "uppercase_ratio",
    "exclamation_count",
    "exclamation_per_100_words",
    "question_count",
    "question_per_100_words",
    "url_count",
    "url_char_count",
    "avg_url_length",
    "url_per_100_words",
    "url_char_ratio",
    "email_address_count",
    "email_per_100_words",
    "total_keyword_count",
    "total_keyword_per_100_words",
    "urgency_keyword_count",
    "urgency_keyword_per_100_words",
    "verification_keyword_count",
    "verification_keyword_per_100_words",
    "credentials_keyword_count",
    "credentials_keyword_per_100_words",
    "financial_keyword_count",
    "financial_keyword_per_100_words",
    "threat_keyword_count",
    "threat_keyword_per_100_words",
    "reward_keyword_count",
    "reward_keyword_per_100_words",
)

LABEL_COLUMN = "Email Type"
POSITIVE_LABEL = "Phishing Email"
NEGATIVE_LABEL = "Safe Email"

RATIO_FEATURES: frozenset[str] = frozenset(
    name for name in FEATURE_NAMES if name.endswith("_ratio")
)


class FeatureError(ValueError):
    """Нарушение канонического контракта признаков."""


class FeatureExtractionUnavailable(RuntimeError):
    """Офлайн-экстрактор признаков недоступен для импорта."""


def _coerce_value(name: str, value: Any) -> float:
    """Приводит значение признака к float и проверяет допустимость."""
    if isinstance(value, bool):
        raise FeatureError(f"признак {name!r} должен быть числом, получено bool")
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise FeatureError(
            f"признак {name!r} должен быть числом, получено {type(value).__name__}"
        ) from exc
    if not math.isfinite(numeric):
        raise FeatureError(f"признак {name!r} должен быть конечным, получено {numeric!r}")
    if numeric < 0.0:
        raise FeatureError(
            f"признак {name!r} должен быть неотрицательным, получено {numeric!r}"
        )
    if name in RATIO_FEATURES and numeric > 1.0:
        raise FeatureError(
            f"признак-отношение {name!r} должно лежать в [0, 1], получено {numeric!r}"
        )
    return numeric


def validate_features(
    features: Mapping[str, float], *, strict: bool = True
) -> dict[str, float]:
    """Возвращает признаки в каноническом порядке ``FEATURE_NAMES``.

    При ``strict=True`` отображение должно содержать ровно 35 канонических
    признаков.  При ``strict=False`` неизвестные ключи игнорируются, а
    отсутствующие признаки заполняются нулями.  Значения должны быть
    конечными и неотрицательными; признаки-отношения — в пределах ``[0, 1]``.
    """

    if not isinstance(features, Mapping):
        raise FeatureError(
            f"признаки должны быть отображением, получено {type(features).__name__}"
        )

    if strict:
        missing = [name for name in FEATURE_NAMES if name not in features]
        unknown = sorted(str(key) for key in features if key not in FEATURE_NAMES)
        if missing or unknown:
            problems: list[str] = []
            if missing:
                problems.append(f"отсутствуют признаки: {', '.join(missing)}")
            if unknown:
                problems.append(f"неизвестные признаки: {', '.join(unknown)}")
            raise FeatureError("; ".join(problems))

    return {
        name: _coerce_value(name, features.get(name, 0.0))
        for name in FEATURE_NAMES
    }


def features_from_text(text: str) -> dict[str, float]:
    """Извлекает канонический вектор признаков из исходного текста письма.

    ``src.extract_features`` импортируется лениво, чтобы API мог сообщить о
    недоступности извлечения признаков без падения при старте приложения.
    """

    if not isinstance(text, str):
        raise FeatureError(f"текст письма должен быть строкой, получено {type(text).__name__}")

    try:
        from src.extract_features import extract_features
    except Exception as exc:
        raise FeatureExtractionUnavailable(
            "офлайн-экстрактор признаков src.extract_features недоступен"
        ) from exc

    try:
        raw_features = extract_features(text)
    except Exception as exc:
        raise FeatureError(f"извлечение признаков завершилось ошибкой: {exc}") from exc

    try:
        return validate_features(raw_features, strict=True)
    except FeatureError as exc:
        raise FeatureError(
            f"экстрактор признаков вернул несовместимый результат: {exc}"
        ) from exc
