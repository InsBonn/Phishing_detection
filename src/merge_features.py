import pandas as pd
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data" / "processed"

old = pd.read_csv(DATA_DIR / "emails_features.csv")
new = pd.read_csv(DATA_DIR / "extra_emails_features.csv")

print("Old dataset:", old.shape)
print("New dataset:", new.shape)

if set(old.columns) != set(new.columns):
    raise ValueError("Dataset columns do not match!")

new = new[old.columns]

combined = pd.concat([old, new], ignore_index=True)

combined = combined.drop_duplicates()

output = DATA_DIR / "emails_features_merged.csv"
combined.to_csv(output, index=False)

print("\nMerged dataset:", combined.shape)
print("\nClass distribution:")
print(combined["Email Type"].value_counts())

print("\nSaved:", output)
