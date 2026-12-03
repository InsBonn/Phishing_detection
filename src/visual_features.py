import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

INPUT_FILE = PROJECT_ROOT / "data" / "processed" / "emails_features.csv"
OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "plots"


def main():
    df = pd.read_csv(INPUT_FILE)

    feature = "exclamation_per_100_words"
    label_column = "Email Type"

    safe = df[df[label_column] == "Safe Email"][feature]
    phishing = df[df[label_column] == "Phishing Email"][feature]

    safe_percent = (safe > 0).mean() * 100
    phishing_percent = (phishing > 0).mean() * 100

    safe_positive = np.log1p(safe[safe > 0])
    phishing_positive = np.log1p(phishing[phishing > 0])

    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    axes[0].bar(
        ["Safe Email", "Phishing Email"],
        [safe_percent, phishing_percent]
    )
    axes[0].set_title("Emails containing exclamation marks")
    axes[0].set_ylabel("Percentage (%)")
    axes[0].set_ylim(0, 100)
    axes[0].grid(axis="y", alpha=0.3)

    axes[1].boxplot(
        [safe_positive, phishing_positive],
        labels=["Safe Email", "Phishing Email"]
    )
    axes[1].set_title("Frequency among emails with !")
    axes[1].set_ylabel("log(1 + exclamation marks per 100 words)")
    axes[1].grid(axis="y", alpha=0.3)

    plt.tight_layout()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    plt.savefig(
        OUTPUT_DIR / "exclamation_analysis.png",
        dpi=300,
        bbox_inches="tight"
    )
    plt.show()


if __name__ == "__main__":
    main()
