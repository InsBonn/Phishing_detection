"""Тесты канонического контракта признаков и интеграции с src-экстрактором."""

from __future__ import annotations

import sys

import pytest

from backend.features import (
    FEATURE_NAMES,
    LABEL_COLUMN,
    NEGATIVE_LABEL,
    POSITIVE_LABEL,
    FeatureError,
    FeatureExtractionUnavailable,
    features_from_text,
    validate_features,
)

CANONICAL_FEATURE_NAMES = (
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


def _valid_row(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {name: 0.0 for name in FEATURE_NAMES}
    row.update(overrides)
    return row


def test_feature_names_match_canonical_contract() -> None:
    assert FEATURE_NAMES == CANONICAL_FEATURE_NAMES, "порядок признаков нарушен"
    assert len(FEATURE_NAMES) == 35, "контракт должен содержать 35 признаков"
    assert LABEL_COLUMN == "Email Type"
    assert POSITIVE_LABEL == "Phishing Email"
    assert NEGATIVE_LABEL == "Safe Email"


def test_validate_features_returns_canonical_order() -> None:
    reversed_row = dict(reversed(list(_valid_row().items())))
    validated = validate_features(reversed_row)
    assert list(validated) == list(FEATURE_NAMES), "порядок ключей не канонический"
    assert all(value == 0.0 for value in validated.values())


def test_validate_features_rejects_missing_and_unknown_keys() -> None:
    with pytest.raises(FeatureError, match="отсутствуют признаки"):
        validate_features({name: 0.0 for name in FEATURE_NAMES[:-1]})

    extra = _valid_row()
    extra["unknown_feature"] = 1.0
    with pytest.raises(FeatureError, match="неизвестные признаки"):
        validate_features(extra)


def test_validate_features_lenient_mode_fills_and_drops_keys() -> None:
    validated = validate_features(
        {"char_count": 3.0, "unknown_feature": 9.0}, strict=False
    )
    assert validated["char_count"] == 3.0
    assert validated["word_count"] == 0.0
    assert "unknown_feature" not in validated


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("char_count", -1.0),
        ("char_count", float("nan")),
        ("char_count", float("inf")),
        ("digit_ratio", 1.0001),
        ("unique_word_ratio", 2.0),
        ("char_count", "не число"),
        ("char_count", True),
    ],
)
def test_validate_features_rejects_invalid_values(name: str, value: object) -> None:
    row = _valid_row(**{name: value})
    with pytest.raises(FeatureError):
        validate_features(row)


def test_validate_features_allows_rates_above_one_and_ratio_boundary() -> None:
    row = _valid_row(url_per_100_words=250.0, digit_ratio=1.0)
    validated = validate_features(row)
    assert validated["url_per_100_words"] == 250.0
    assert validated["digit_ratio"] == 1.0


@pytest.mark.parametrize(
    "text",
    [
        (
            "URGENT! Verify your account immediately: "
            "https://example.com/login?user=42 Password expired. "
            "Contact support@example.com now!"
        ),
        "Привет, команда!\n\nОбед в полдень.\n\nСпасибо,\nСаша",
        "",
    ],
)
def test_features_from_text_matches_source_extractor(text: str) -> None:
    from src.extract_features import extract_features as source_extract

    expected = source_extract(text)
    actual = features_from_text(text)

    assert list(actual) == list(FEATURE_NAMES), "порядок ключей не канонический"
    for name in FEATURE_NAMES:
        assert actual[name] == pytest.approx(
            float(expected[name])
        ), f"расхождение с src-экстрактором по признаку {name}"


def test_features_from_text_rejects_extractor_contract_mismatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import src.extract_features as source

    monkeypatch.setattr(source, "extract_features", lambda text: {"char_count": 1.0})
    with pytest.raises(FeatureError, match="несовместимый результат"):
        features_from_text("проверка контракта")


def test_features_from_text_reports_unavailable_extractor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "src.extract_features", None)
    with pytest.raises(FeatureExtractionUnavailable):
        features_from_text("проверка доступности")
