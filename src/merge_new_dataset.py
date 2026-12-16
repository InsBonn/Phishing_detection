import pandas as pd
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data" / "raw"

train = pd.read_parquet(DATA_DIR / "train-00000-of-00001.parquet")
test = pd.read_parquet(DATA_DIR / "test-00000-of-00001.parquet")

df = pd.concat([train, test], ignore_index=True)

print("Train:", len(train))
print("Test:", len(test))
print("Combined:", len(df))
print("Columns:", df.columns.tolist())
print("\nClass distribution:")
print(df["email_type"].value_counts(dropna=False))

output = DATA_DIR / "extra_emails_raw.csv"
df.to_csv(output, index=False)

print("\nSaved:", output)
