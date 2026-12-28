"""
Marketplace Delivery Performance Analysis (JForce Solutions, Task 1)

Question: for orders delivered in May 2026, what is the on-time delivery rate
by courier?

    actual_transit_days = delivered_at - shipped_at
    On Time             = actual_transit_days <= promised_days, otherwise Late

Run:  python task_analysis.py
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # render straight to file; no display needed
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from matplotlib.ticker import MaxNLocator, PercentFormatter

# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
INPUT_CSV = BASE_DIR / "task1_marketplace_delivery_sla_raw.csv"
SUMMARY_CSV = BASE_DIR / "courier_delivery_summary.csv"
AUDIT_CSV = BASE_DIR / "may_2026_delivery_order_audit.csv"
CHART_RATE = BASE_DIR / "chart1_on_time_rate_by_courier.png"
CHART_COUNTS = BASE_DIR / "chart2_on_time_vs_late_counts.png"

PERIOD_START = pd.Timestamp("2026-05-01")
PERIOD_END = pd.Timestamp("2026-06-01")  # exclusive, so all of 31 May is kept
PERIOD_LABEL = "May 2026"

DATE_FORMAT = "%d-%m-%y"  # source is DD-MM-YY; never let pandas guess
DATE_COLUMNS = ["order_date", "shipped_at", "delivered_at", "updated_at"]
REQUIRED_COLUMNS = DATE_COLUMNS + [
    "order_id", "courier", "order_status", "promised_days", "is_test_order",
]

# Key = name in lower case with everything but letters and digits removed.
# A name that is not listed is kept as written and flagged, never guessed.
COURIER_NAMES = {
    "shipquick": "ShipQuick",
    "fastbee": "FastBee",
    "bluedart": "Blue Dart",
}

AUDIT_COLUMNS = [
    "order_id", "courier", "shipped_at", "delivered_at",
    "promised_days", "actual_transit_days", "delivery_status",
]
SUMMARY_COLUMNS = ["courier", "eligible_orders", "on_time_orders", "on_time_rate"]
SMALL_SAMPLE = 30  # below this, a courier's rate is treated as descriptive only

COLOR_ON_TIME, COLOR_LATE = "#257de0", "#f47230"  # colour-blind-safe pair
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"


# --------------------------------------------------------------------------
# Load and inspect
# --------------------------------------------------------------------------
def load_data(path: Path) -> pd.DataFrame:
    """Read the CSV as text, so that no value is changed before it is checked."""
    if not path.is_file():
        raise FileNotFoundError(f"Input file not found: {path}")
    df = pd.read_csv(path, dtype=str)
    df.columns = df.columns.str.strip()
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Input file is missing required columns: {missing}")
    if df.empty:
        raise ValueError("Input file has no data rows.")
    df = df.apply(lambda col: col.str.strip()).replace("", np.nan)
    df.insert(0, "csv_line", np.arange(2, len(df) + 2))  # line 1 is the header
    return df


def inspect_data(raw: pd.DataFrame, clean: pd.DataFrame) -> None:
    """Print dimensions, types before/after conversion, and missing values."""
    section("1. DATASET INSPECTION")
    columns = raw.columns.drop("csv_line")
    print(f"Rows: {len(raw)}   Columns: {len(columns)}\n")
    print(pd.DataFrame({
        "raw_dtype": raw[columns].dtypes.astype(str),
        "clean_dtype": clean[columns].dtypes.astype(str),
        "missing": raw[columns].isna().sum(),
        "unique": raw[columns].nunique(),
    }).to_string())


# --------------------------------------------------------------------------
# Clean
# --------------------------------------------------------------------------
def clean_data(raw: pd.DataFrame) -> pd.DataFrame:
    """Convert types and standardise text. Every row is kept."""
    df = raw.copy()
    for col in DATE_COLUMNS:
        df[col] = pd.to_datetime(df[col], format=DATE_FORMAT, errors="coerce")
    df["promised_days"] = pd.to_numeric(df["promised_days"], errors="coerce")
    df["order_status"] = df["order_status"].str.lower()
    df["is_test_order"] = df["is_test_order"].str.lower().map(
        {"yes": True, "true": True, "1": True, "no": False, "false": False, "0": False}
    )
    key = df["courier"].str.lower().str.replace(r"[^a-z0-9]", "", regex=True)
    df["courier"] = key.map(COURIER_NAMES).fillna(df["courier"])
    df["actual_transit_days"] = (df["delivered_at"] - df["shipped_at"]).dt.days
    return df


def mark_superseded(df: pd.DataFrame) -> pd.Series:
    """
    True for every duplicate row that is not the latest version of its order.

    The latest updated_at wins; an unreadable updated_at ranks lowest, and a tie
    goes to the row further down the file. The latest version is chosen BEFORE
    any other filter: otherwise an order that was delivered and later corrected
    to cancelled would wrongly come back through its older row.
    """
    ranked = df.sort_values(["updated_at", "csv_line"], na_position="first")
    has_id = ranked["order_id"].notna()
    return (ranked.duplicated("order_id", keep="last") & has_id).reindex(df.index)


def assign_exclusions(df: pd.DataFrame) -> pd.DataFrame:
    """
    Give each row the first exclusion reason that applies ('' = eligible).

    A negative promised_days is NOT a reason to exclude: the assignment's formula
    is applied literally, and find_quality_issues() flags the value separately.
    """
    in_period = df["delivered_at"].ge(PERIOD_START) & df["delivered_at"].lt(PERIOD_END)
    rules = [
        (df["order_id"].isna(), "Missing order_id"),
        (mark_superseded(df), "Duplicate row: latest version of this order kept"),
        (df["is_test_order"].isna(), "Unrecognised is_test_order value"),
        (df["is_test_order"].eq(True), "Test order"),
        (df["order_status"].ne("delivered"), "Not delivered"),
        (df["delivered_at"].isna(), "Missing or invalid delivered_at"),
        (~in_period, f"Delivered outside {PERIOD_LABEL}"),
        (df["shipped_at"].isna(), "Missing or invalid shipped_at"),
        (df["actual_transit_days"].lt(0), "Delivered before it was shipped"),
        (df["promised_days"].isna(), "Missing or non-numeric promised_days"),
        (df["courier"].isna(), "Missing courier"),
    ]
    df = df.copy()
    df["exclusion_reason"] = np.select(
        [mask.fillna(False).to_numpy(dtype=bool) for mask, _ in rules],
        [reason for _, reason in rules],
        default="",
    )
    return df


def find_quality_issues(raw: pd.DataFrame, df: pd.DataFrame) -> list[str]:
    """Describe problems in the data, whether or not they affect the metric."""
    issues = []

    def note(mask: pd.Series, message: str) -> None:
        rows = df[mask.fillna(False).astype(bool)]
        if len(rows):
            where = ", ".join(f"{r.order_id} (line {r.csv_line})" for r in rows.itertuples())
            issues.append(f"{message}: {where}")

    raw_columns = raw.columns.drop("csv_line")
    for order_id, group in raw.groupby("order_id"):
        if len(group) > 1:
            changed = [c for c in raw_columns if group[c].nunique(dropna=False) > 1]
            detail = f"rows differ in {', '.join(changed)}" if changed else "exact copies"
            issues.append(f"Duplicate order {order_id}: {len(group)} rows, {detail}")

    for col in DATE_COLUMNS:
        note(raw[col].isna(), f"Missing {col}")
        note(raw[col].notna() & df[col].isna(), f"Unreadable {col}")
    note(df["promised_days"].isna(), "Missing or non-numeric promised_days")
    note(df["promised_days"].lt(0), "Negative promised_days (kept and scored, needs review)")
    note(df["actual_transit_days"].lt(0), "Delivered before it was shipped")
    note(df["is_test_order"].isna(), "Unrecognised is_test_order value")
    note(df["courier"].isna(), "Missing courier")

    for name, group in raw.assign(clean=df["courier"]).groupby("clean"):
        spellings = sorted(group["courier"].unique())
        if name not in COURIER_NAMES.values():
            issues.append(f"Unknown courier kept as written: {name}")
        elif spellings != [name]:
            issues.append(f"Courier standardised to '{name}' from: {', '.join(spellings)}")
    return issues


# --------------------------------------------------------------------------
# Metric
# --------------------------------------------------------------------------
def classify_delivery(df: pd.DataFrame) -> pd.DataFrame:
    """Apply the assignment's On Time / Late rule."""
    df = df.copy()
    df["actual_transit_days"] = df["actual_transit_days"].astype(int)
    on_time = df["actual_transit_days"] <= df["promised_days"]
    df["delivery_status"] = np.where(on_time, "On Time", "Late")
    return df


def build_summary(orders: pd.DataFrame) -> pd.DataFrame:
    """One row per courier. Ties are ordered by volume, then by name."""
    summary = (
        orders.assign(on_time=orders["delivery_status"].eq("On Time"))
        .groupby("courier", as_index=False)
        .agg(eligible_orders=("order_id", "count"), on_time_orders=("on_time", "sum"))
    )
    summary["on_time_rate"] = summary["on_time_orders"] / summary["eligible_orders"]
    return summary.sort_values(
        ["on_time_rate", "eligible_orders", "courier"], ascending=[False, False, True]
    ).reset_index(drop=True)[SUMMARY_COLUMNS]


# --------------------------------------------------------------------------
# Charts
# --------------------------------------------------------------------------
def new_chart(title: str, subtitle: str, ylabel: str):
    """Create a figure with the shared look of both charts."""
    sns.set_theme(style="white", font="DejaVu Sans")
    fig, ax = plt.subplots(figsize=(8, 5.4))
    fig.subplots_adjust(top=0.80, bottom=0.17, left=0.13, right=0.96)
    fig.text(0.13, 0.935, title, fontsize=15, fontweight="bold", color=INK)
    fig.text(0.13, 0.885, subtitle, fontsize=10, color=MUTED)
    ax.set_xlabel("Courier", color=MUTED, labelpad=8)
    ax.set_ylabel(ylabel, color=MUTED, labelpad=8)
    ax.tick_params(colors=MUTED)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    sns.despine(ax=ax, left=True)
    ax.spines["bottom"].set_color("#bfbfbf")
    return fig, ax


def courier_labels(summary: pd.DataFrame) -> list[str]:
    return [f"{r.courier}\n(n = {r.eligible_orders})" for r in summary.itertuples()]


def plot_on_time_rate(summary: pd.DataFrame, path: Path) -> None:
    fig, ax = new_chart(
        "On-Time Delivery Rate by Courier",
        f"Orders delivered in {PERIOD_LABEL}; n = eligible orders. Read rates with n in mind.",
        "On-time delivery rate (%)",
    )
    percent = summary["on_time_rate"] * 100
    sns.barplot(x=summary["courier"], y=percent, color=COLOR_ON_TIME,
                saturation=1, width=0.35, ax=ax)
    ax.bar_label(ax.containers[0], fmt="%.1f%%", padding=4, color=INK, fontweight="bold")
    ax.set(xlabel="Courier", ylabel="On-time delivery rate (%)", ylim=(0, 110))
    ax.set_yticks(range(0, 101, 20))
    ax.yaxis.set_major_formatter(PercentFormatter())
    ax.set_xticks(range(len(summary)), courier_labels(summary), color=INK)
    fig.savefig(path, dpi=200)
    plt.close(fig)


def plot_status_counts(summary: pd.DataFrame, path: Path) -> None:
    fig, ax = new_chart(
        "On-Time vs Late Orders by Courier",
        f"Orders delivered in {PERIOD_LABEL}; n = eligible orders",
        "Number of orders",
    )
    x = np.arange(len(summary))
    on_time = summary["on_time_orders"].to_numpy()
    late = summary["eligible_orders"].to_numpy() - on_time
    for label, counts, bottom, color, ink in [
        ("On Time", on_time, np.zeros(len(x)), COLOR_ON_TIME, "white"),
        ("Late", late, on_time, COLOR_LATE, INK),
    ]:
        bars = ax.bar(x, counts, bottom=bottom, width=0.35, color=color,
                      edgecolor="white", linewidth=1.5, label=label)
        # Zero-height segments get no label
        ax.bar_label(bars, labels=[str(c) if c else "" for c in counts],
                     label_type="center", color=ink, fontweight="bold")
    ax.set_ylim(0, summary["eligible_orders"].max() * 1.15)
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    ax.set_xticks(x, courier_labels(summary), color=INK)
    ax.legend(loc="lower right", bbox_to_anchor=(1, 1.0), ncols=2,
              frameon=False, labelcolor=INK)
    fig.savefig(path, dpi=200)
    plt.close(fig)


# --------------------------------------------------------------------------
# Reporting, export and validation
# --------------------------------------------------------------------------
def section(title: str) -> None:
    print(f"\n{'=' * 78}\n{title}\n{'=' * 78}")


def report_exclusions(df: pd.DataFrame) -> None:
    section("3. EXCLUDED RECORDS")
    excluded = df[df["exclusion_reason"] != ""]
    print(f"{len(df)} raw rows - {len(excluded)} excluded = "
          f"{len(df) - len(excluded)} eligible orders\n")
    if len(excluded):
        print(excluded[["csv_line", "order_id", "courier", "exclusion_reason"]]
              .to_string(index=False))


def report_results(orders: pd.DataFrame, summary: pd.DataFrame) -> None:
    section(f"4. COURIER SUMMARY ({PERIOD_LABEL})")
    print(summary.to_string(index=False, float_format="{:.4f}".format))

    total, on_time = len(orders), int(orders["delivery_status"].eq("On Time").sum())
    section("5. KEY METRICS")
    print(f"Total eligible orders : {total}")
    print(f"Total on-time orders  : {on_time}")
    print(f"Total late orders     : {total - on_time}")
    print(f"Overall on-time rate  : {on_time / total:.1%}")

    # Name every courier that shares the top or bottom rate, not just the first
    rates = summary["on_time_rate"]
    for label, value in [("Best-performing", rates.max()), ("Lowest-performing", rates.min())]:
        names = summary.loc[rates.eq(value), "courier"].tolist()
        tie = " (tie)" if len(names) > 1 else ""
        print(f"{label:<22}: {', '.join(names)} at {value:.1%}{tie}")

    print("\nDifference from the overall rate:")
    for row in summary.itertuples():
        gap = (row.on_time_rate - on_time / total) * 100
        print(f"  {row.courier:<12} {row.on_time_rate:>6.1%}  ({gap:+.1f} points, "
              f"n = {row.eligible_orders})")

    if summary["eligible_orders"].min() < SMALL_SAMPLE:
        print(f"\nCAUTION: at least one courier has fewer than {SMALL_SAMPLE} orders. These "
              "rates describe\nthis file only and are not evidence that one courier is better.")


def report_negative_promise_impact(orders: pd.DataFrame) -> None:
    """Show how much the flagged negative promises affect the results."""
    negative = orders["promised_days"] < 0
    if not negative.any():
        return
    section("6. FLAGGED ORDERS: NEGATIVE promised_days (INCLUDED ABOVE)")
    print(orders.loc[negative, AUDIT_COLUMNS].to_string(index=False))
    rest = orders[~negative]
    if rest.empty:
        return
    print("\nFor comparison only, the results without these orders:\n")
    print(build_summary(rest).to_string(index=False, float_format="{:.4f}".format))
    print(f"\nOverall on-time rate would be {rest['delivery_status'].eq('On Time').mean():.1%}")


def export_tables(orders: pd.DataFrame, summary: pd.DataFrame) -> None:
    summary.to_csv(SUMMARY_CSV, index=False, float_format="%.4f")
    orders.sort_values(["courier", "order_id"])[AUDIT_COLUMNS].to_csv(
        AUDIT_CSV, index=False, date_format="%Y-%m-%d"
    )


def validate_outputs() -> None:
    """Re-read the saved files and rebuild the summary from the audit CSV."""
    section("7. OUTPUT VALIDATION")
    audit = pd.read_csv(AUDIT_CSV, parse_dates=["shipped_at", "delivered_at"])
    summary = pd.read_csv(SUMMARY_CSV)
    days = (audit["delivered_at"] - audit["shipped_at"]).dt.days
    status = np.where(days <= audit["promised_days"], "On Time", "Late")
    rebuilt = build_summary(audit.assign(delivery_status=status)).round(4)
    checks = {
        "Summary has exactly the required columns": list(summary.columns) == SUMMARY_COLUMNS,
        "Audit has exactly the required columns": list(audit.columns) == AUDIT_COLUMNS,
        "Audit order IDs are unique": audit["order_id"].is_unique,
        "All audit deliveries fall in the period": bool(
            audit["delivered_at"].between(PERIOD_START, PERIOD_END, inclusive="left").all()),
        "Transit days and status recompute correctly": bool(
            days.eq(audit["actual_transit_days"]).all()
            and (status == audit["delivery_status"]).all()),
        "Summary matches a rebuild from the audit": rebuilt.equals(summary),
        "Both charts are valid PNG files": all(
            p.read_bytes().startswith(b"\x89PNG\r\n\x1a\n") for p in (CHART_RATE, CHART_COUNTS)),
    }
    for name, passed in checks.items():
        print(f"[{'PASS' if passed else 'FAIL'}] {name}")
    if not all(checks.values()):
        raise ValueError("Output validation failed.")
    print("\nFiles saved in", BASE_DIR)
    for path in (SUMMARY_CSV, AUDIT_CSV, CHART_RATE, CHART_COUNTS):
        print(f"  {path.name} ({path.stat().st_size:,} bytes)")


# --------------------------------------------------------------------------
def main() -> int:
    try:
        raw = load_data(INPUT_CSV)
        df = assign_exclusions(clean_data(raw))
        inspect_data(raw, df)

        section("2. DATA-QUALITY FINDINGS")
        for issue in find_quality_issues(raw, df):
            print(f"- {issue}")
        report_exclusions(df)

        eligible = df[df["exclusion_reason"] == ""]
        if eligible.empty:
            raise ValueError(f"No eligible orders were delivered in {PERIOD_LABEL}.")
        orders = classify_delivery(eligible)
        summary = build_summary(orders)
        report_results(orders, summary)
        report_negative_promise_impact(orders)

        export_tables(orders, summary)
        plot_on_time_rate(summary, CHART_RATE)
        plot_status_counts(summary, CHART_COUNTS)
        validate_outputs()
    except (OSError, ValueError) as exc:  # includes missing files and parse errors
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
