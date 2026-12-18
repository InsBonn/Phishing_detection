import pandas as pd
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
INPUT_FILE = PROJECT_ROOT / "data" / "raw" / "extra_emails_raw.csv"
OUTPUT_FILE = PROJECT_ROOT / "data" / "processed" / "extra_emails_validated.csv"


def main():
    df = pd.read_csv(INPUT_FILE)

    print("Before cleaning:", len(df))

    df = df.dropna(subset=["text", "email_type"]).copy()

    df["text"] = df["text"].astype(str).str.strip()
    df["email_type"] = df["email_type"].astype(str).str.strip().str.lower()

    df = df[df["text"] != ""]
    df = df.drop_duplicates(subset=["text"])

    label_mapping = {
        "safe email": "Safe Email",
        "phishing email": "Phishing Email"
    }

    df["email_type"] = df["email_type"].map(label_mapping)
    df = df.dropna(subset=["email_type"])

    df = df.rename(columns={
        "text": "Email Text",
        "email_type": "Email Type"
    })

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUTPUT_FILE, index=False)

    print("After cleaning:", len(df))
    print("\nClass distribution:")
    print(df["Email Type"].value_counts())
    print("\nSaved:", OUTPUT_FILE)


if __name__ == "__main__":
    main()
