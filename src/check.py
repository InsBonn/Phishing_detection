import pandas as pd
import numpy as np
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FILE = PROJECT_ROOT / "data" / "processed" / "emails_features_merged.csv"

df = pd.read_csv(FILE)

numeric = df.select_dtypes(include=np.number)

print("=== DATASET CHECK ===")
print("Shape:", df.shape)
print("Missing values:", df.isna().sum().sum())
print("Infinite values:", np.isinf(numeric).sum().sum())
print("Negative values:", (numeric < 0).sum().sum())

print("\n=== LABELS ===")
print(df["Email Type"].value_counts())

print("\n=== DUPLICATES ===")
print("Exact duplicate rows:", df.duplicated().sum())

print("\n=== FEATURE COLUMNS ===")
print("Numeric features:", len(numeric.columns))
print("Columns:", df.columns.tolist())
