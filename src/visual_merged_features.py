import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]

INPUT_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "emails_features_merged.csv"
)

OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "plots"
OUTPUT_FILE = OUTPUT_DIR / "exclamation_analysis_merged.png"


def main():
    df = pd.read_csv(INPUT_FILE)

    feature = "exclamation_per_100_words"
    label = "Email Type"

    classes = ["Safe Email", "Phishing Email"]

    percentages = (
        df.assign(has_exclamation=df[feature] > 0)
        .groupby(label)["has_exclamation"]
        .mean()
        .reindex(classes)
        * 100
    )

    nonzero_data = [
        np.log1p(df.loc[df[label] == cls, feature])
        for cls in classes
    ]

    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    axes[0].bar(percentages.index, percentages.values)
    axes[0].set_title("Emails Containing Exclamation Marks")
    axes[0].set_ylabel("Percentage of Emails (%)")
    axes[0].set_ylim(0, 100)

    axes[1].boxplot(
        nonzero_data,
        tick_labels=classes
    )
    axes[1].set_title("Exclamation Marks per 100 Words")
    axes[1].set_ylabel("log(1 + exclamation rate)")

    fig.suptitle("Exclamation Mark Analysis: Merged Dataset")
    plt.tight_layout()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    plt.savefig(OUTPUT_FILE, dpi=300, bbox_inches="tight")
    plt.close()

    print("Visualization saved:", OUTPUT_FILE)
    print("\nPercentage of emails containing exclamation marks:")
    print(percentages)


if __name__ == "__main__":
    main()
