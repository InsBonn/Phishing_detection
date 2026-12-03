import pandas as pd
import numpy as np
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

FEATURES_FILE = PROJECT_ROOT / "data" / "processed" / "emails_features.csv"
SOURCE_FILE = PROJECT_ROOT / "data" / "processed" / "emails_validated.csv"


def main():
    features = pd.read_csv(FEATURES_FILE)
    source = pd.read_csv(SOURCE_FILE)

    errors = []

    required_columns = [
        "Email Type",
        "char_count", "word_count", "line_count", "empty_line_count",
        "avg_word_length", "unique_word_ratio",
        "digit_count", "digit_ratio", "uppercase_count", "uppercase_ratio",
        "exclamation_count", "exclamation_per_100_words",
        "question_count", "question_per_100_words",
        "url_count", "url_char_count", "avg_url_length",
        "url_per_100_words", "url_char_ratio",
        "email_address_count", "email_per_100_words",
        "total_keyword_count",
        "urgency_keyword_count", "urgency_keyword_per_100_words",
        "verification_keyword_count", "verification_keyword_per_100_words",
        "credentials_keyword_count", "credentials_keyword_per_100_words",
        "financial_keyword_count", "financial_keyword_per_100_words",
        "threat_keyword_count", "threat_keyword_per_100_words",
        "reward_keyword_count", "reward_keyword_per_100_words"
    ]

    missing_columns = [
        column for column in required_columns
        if column not in features.columns
    ]

    if missing_columns:
        errors.append(f"Отсутствуют столбцы: {missing_columns}")

    if len(features.columns) - 1 != 35:
        errors.append("Количество признаков не равно 35")

    if len(features) != len(source):
        errors.append("Количество записей не совпадает")

    numeric = features.select_dtypes(include="number")

    if features.isna().sum().sum() > 0:
        errors.append("Обнаружены пропущенные значения")

    if not np.isfinite(numeric.to_numpy()).all():
        errors.append("Обнаружены бесконечные значения")

    if (numeric < 0).any().any():
        errors.append("Обнаружены отрицательные значения")

    ratio_columns = [
        "uppercase_ratio",
        "digit_ratio",
        "url_char_ratio",
        "unique_word_ratio"
    ]

    for column in ratio_columns:
        if column in features.columns:
            if not features[column].between(0, 1).all():
                errors.append(f"Некорректные значения в {column}")

    if not missing_columns:
        word_count = features["word_count"].replace(0, np.nan)
        char_count = features["char_count"].replace(0, np.nan)

        checks = {
            "exclamation_per_100_words":
                (features["exclamation_count"] / word_count * 100).fillna(0),
            "question_per_100_words":
                (features["question_count"] / word_count * 100).fillna(0),
            "url_per_100_words":
                (features["url_count"] / word_count * 100).fillna(0),
            "email_per_100_words":
                (features["email_address_count"] / word_count * 100).fillna(0),
            "url_char_ratio":
                (features["url_char_count"] / char_count).fillna(0)
        }

        for column, expected in checks.items():
            if not np.allclose(features[column], expected, atol=1e-8):
                errors.append(f"Формула не совпадает для {column}")

        keyword_columns = [
            "urgency_keyword_count",
            "verification_keyword_count",
            "credentials_keyword_count",
            "financial_keyword_count",
            "threat_keyword_count",
            "reward_keyword_count"
        ]

        expected_total = features[keyword_columns].sum(axis=1)

        if not expected_total.equals(features["total_keyword_count"]):
            errors.append("Ошибка подсчёта общего количества ключевых слов")

    if "Email Type" in source.columns and "Email Type" in features.columns:
        if not features["Email Type"].equals(source["Email Type"]):
            errors.append("Метки или порядок записей не совпадают")
    else:
        errors.append("Отсутствует столбец Email Type")

    if errors:
        print("\n".join(errors))
    else:
        print("Все автоматические проверки пройдены!")


if __name__ == "__main__":
    main()

