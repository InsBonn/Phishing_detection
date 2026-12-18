import re
import pandas as pd
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

INPUT_FILE = PROJECT_ROOT / "data" / "processed" / "extra_emails_validated.csv"
OUTPUT_FILE = PROJECT_ROOT / "data" / "processed" / "extra_emails_features.csv"

URL_PATTERN = re.compile(
    r"https?://[^\s<>\"']+|www\.[^\s<>\"']+",
    re.IGNORECASE
)

EMAIL_PATTERN = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
)

WORD_PATTERN = re.compile(r"\b\w+\b", re.UNICODE)

KEYWORDS = {
    "urgency": [
        "urgent", "immediately", "asap", "now",
        "urgent action", "limited time"
    ],
    "verification": [
        "verify", "verification", "confirm",
        "validate", "update your account"
    ],
    "credentials": [
        "password", "login", "username",
        "credentials", "sign in"
    ],
    "financial": [
        "bank", "payment", "invoice",
        "account", "transaction"
    ],
    "threat": [
        "suspended", "blocked", "locked",
        "unauthorized", "security alert"
    ],
    "reward": [
        "winner", "free", "prize",
        "giveaway", "congratulations"
    ]
}


def extract_features(text):
    if pd.isna(text):
        text = ""

    text = str(text)
    text_lower = text.lower()

    words = WORD_PATTERN.findall(text)
    word_count = len(words)
    char_count = len(text)

    letters = [char for char in text if char.isalpha()]
    uppercase_count = sum(char.isupper() for char in letters)

    urls = URL_PATTERN.findall(text)
    url_count = len(urls)
    url_char_count = sum(len(url) for url in urls)

    email_address_count = len(EMAIL_PATTERN.findall(text))

    digit_count = sum(char.isdigit() for char in text)
    exclamation_count = text.count("!")
    question_count = text.count("?")

    keyword_counts = {}

    for category, keyword_list in KEYWORDS.items():
        count = sum(
            len(re.findall(r"\b" + re.escape(keyword) + r"\b", text_lower))
            for keyword in keyword_list
        )

        keyword_counts[f"{category}_keyword_count"] = count
        keyword_counts[f"{category}_keyword_per_100_words"] = (
            count / word_count * 100 if word_count else 0
        )

    total_keyword_count = sum(
        keyword_counts[f"{category}_keyword_count"]
        for category in KEYWORDS
    )

    features = {
        "char_count": char_count,
        "word_count": word_count,
        "line_count": len(text.splitlines()),
        "empty_line_count": sum(
            line.strip() == "" for line in text.splitlines()
        ),
        "avg_word_length": (
            sum(map(len, words)) / word_count if word_count else 0
        ),
        "unique_word_ratio": (
            len(set(word.lower() for word in words)) / word_count
            if word_count else 0
        ),
        "digit_count": digit_count,
        "digit_ratio": digit_count / char_count if char_count else 0,
        "uppercase_count": uppercase_count,
        "uppercase_ratio": (
            uppercase_count / len(letters) if letters else 0
        ),
        "exclamation_count": exclamation_count,
        "exclamation_per_100_words": (
            exclamation_count / word_count * 100 if word_count else 0
        ),
        "question_count": question_count,
        "question_per_100_words": (
            question_count / word_count * 100 if word_count else 0
        ),
        "url_count": url_count,
        "url_char_count": url_char_count,
        "avg_url_length": (
            url_char_count / url_count if url_count else 0
        ),
        "url_per_100_words": (
            url_count / word_count * 100 if word_count else 0
        ),
        "url_char_ratio": (
            url_char_count / char_count if char_count else 0
        ),
        "email_address_count": email_address_count,
        "email_per_100_words": (
            email_address_count / word_count * 100 if word_count else 0
        ),
        "total_keyword_count": total_keyword_count,
        "total_keyword_per_100_words": (
            total_keyword_count / word_count * 100 if word_count else 0
        )
    }

    features.update(keyword_counts)

    return features


def main():
    df = pd.read_csv(INPUT_FILE)

    feature_rows = df["Email Text"].apply(extract_features)
    features_df = pd.DataFrame(feature_rows.tolist())
    features_df["Email Type"] = df["Email Type"]

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    features_df.to_csv(OUTPUT_FILE, index=False)


if __name__ == "__main__":
    main()
