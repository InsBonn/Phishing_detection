import pandas as pd
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

INPUT_FILE = PROJECT_ROOT / "data" / "processed" / "emails_features_merged.csv"
OUTPUT_FILE = PROJECT_ROOT / "data" / "processed" / "feature_analysis_merged.csv"


def main():
    df = pd.read_csv(INPUT_FILE)

    label_column = "Email Type"

    safe = df[df[label_column] == "Safe Email"]
    phishing = df[df[label_column] == "Phishing Email"]

    feature_columns = df.select_dtypes(include="number").columns

    analysis = pd.DataFrame({
        "safe_mean": safe[feature_columns].mean(),
        "phishing_mean": phishing[feature_columns].mean(),
        "safe_median": safe[feature_columns].median(),
        "phishing_median": phishing[feature_columns].median(),
        "safe_nonzero_percent": (safe[feature_columns] > 0).mean() * 100,
        "phishing_nonzero_percent": (phishing[feature_columns] > 0).mean() * 100,
    })

    analysis["mean_difference"] = analysis["phishing_mean"] - analysis["safe_mean"]
    analysis["median_difference"] = analysis["phishing_median"] - analysis["safe_median"]
    analysis["nonzero_difference_pp"] = (
        analysis["phishing_nonzero_percent"] - analysis["safe_nonzero_percent"]
    )

    analysis = analysis.sort_values(
        "mean_difference",
        key=abs,
        ascending=False
    )

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    analysis.to_csv(OUTPUT_FILE)


if __name__ == "__main__":
    main()