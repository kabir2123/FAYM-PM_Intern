

import csv
import math
import re
import statistics
from collections import Counter
from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt
from pypdf import PdfReader


DATA_FILE = Path("Data Set (2).pdf")
OUTPUT_DIR = Path("outputs")


TRANSACTION_PATTERN = re.compile(
    r"(\d{1,2}/\d{1,2}/2020)\s+(\d+)\s+(\d+)"
    r"(IMPS|IFT|NEFT|UPI|RTGS)\s+(CREDIT|DEBIT)\s+([0-9A-F]+)\s+(\d+)\s+(\d+)"
)


def extract_transactions(pdf_path):
    """Return the transaction rows found in the supplied PDF."""
    pdf_text = "\n".join(page.extract_text() or "" for page in PdfReader(pdf_path).pages)
    raw_rows = TRANSACTION_PATTERN.findall(pdf_text)

    
    if len(raw_rows) != 501:
        raise ValueError(f"Expected 501 transactions, found {len(raw_rows)}")

    transactions = []
    for date_text, user_id, amount, rail, direction, transaction_id, month, _ in raw_rows:
        transactions.append(
            {
                "transaction_time": datetime.strptime(date_text, "%m/%d/%Y").date(),
                "user_id": int(user_id),
                "transaction_amt": int(amount),
                "narration": rail,
                "transaction_type": direction,
                "txn_id": transaction_id,
                "month": int(month),
            }
        )
    return transactions


def save_clean_data(transactions):
    OUTPUT_DIR.mkdir(exist_ok=True)
    with (OUTPUT_DIR / "transactions_cleaned.csv").open("w", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=transactions[0].keys())
        writer.writeheader()
        writer.writerows(transactions)


def get_summary(amounts):
    quartiles = statistics.quantiles(amounts, n=4, method="inclusive")
    return {
        "count": len(amounts),
        "total": sum(amounts),
        "minimum": min(amounts),
        "q1": quartiles[0],
        "median": statistics.median(amounts),
        "q3": quartiles[2],
        "maximum": max(amounts),
        "mean": statistics.mean(amounts),
        "sample_std_dev": statistics.stdev(amounts),
        "sample_variance": statistics.variance(amounts),
        "iqr": quartiles[2] - quartiles[0],
    }


def save_summary(summary):
    with (OUTPUT_DIR / "load_amount_statistical_summary.csv").open("w", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=summary.keys())
        writer.writeheader()
        writer.writerow(summary)


def make_chart(amounts, mean, standard_deviation):
    """Save a histogram with normal-fit curve and a box plot."""
    x_values = range(min(amounts), max(amounts) + 1, 25)
    normal_curve = [
        math.exp(-0.5 * ((x - mean) / standard_deviation) ** 2)
        / (standard_deviation * math.sqrt(2 * math.pi))
        for x in x_values
    ]

    figure, axes = plt.subplots(1, 2, figsize=(14, 5))
    axes[0].hist(amounts, bins=20, density=True, color="#4C78A8", edgecolor="white")
    axes[0].plot(x_values, normal_curve, color="#E45756", linewidth=2, label="Normal fit")
    axes[0].axvline(mean, color="#333333", linestyle="--", label=f"Mean: {mean:,.1f}")
    axes[0].set_title("Transaction amount distribution")
    axes[0].set_xlabel("Transaction amount")
    axes[0].set_ylabel("Density")
    axes[0].legend()

    axes[1].boxplot(amounts, orientation="horizontal", patch_artist=True,
                    boxprops={"facecolor": "#72B7B2"})
    axes[1].set_title("Transaction amount box plot")
    axes[1].set_xlabel("Transaction amount")

    figure.tight_layout()
    figure.savefig(OUTPUT_DIR / "load_amount_bell_curve_and_box_plot.png", dpi=180)


def main():
    transactions = extract_transactions(DATA_FILE)
    save_clean_data(transactions)

    amounts = [row["transaction_amt"] for row in transactions]
    summary = get_summary(amounts)
    save_summary(summary)
    make_chart(amounts, summary["mean"], summary["sample_std_dev"])

    category_counts = Counter(row["narration"] for row in transactions)
    imps_debits = sorted(
        {row["transaction_amt"] for row in transactions
         if row["narration"] == "IMPS" and row["transaction_type"] == "DEBIT"},
        reverse=True,
    )

    print(f"Transactions extracted: {len(transactions)}")
    print("Category counts:", dict(sorted(category_counts.items())))
    print("7th highest distinct IMPS debit:", imps_debits[6])
    print("Summary:", summary)


if __name__ == "__main__":
    main()
