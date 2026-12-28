"""Compare funded and rejected LendingClub cohorts using aggregate CSV statistics."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import duckdb
import pandas as pd


POLICY = {
    "years": [2007, 2018],
    "amount_range_usd": [0, 50_000],
    "dti_range_pct": [0, 100],
    "amount_band_upper_edges_exclusive": [5_000, 10_000, 15_000, 25_000],
    "dti_band_upper_edges_exclusive": [10, 20, 30, 40, 60],
    "thin_funded_cell_count": 30,
    "funded_date": "issue_d (origination month)",
    "rejected_date": "Application Date (application day)",
    "funded_amount": "loan_amnt (listed loan amount, possibly adjusted)",
    "rejected_amount": "Amount Requested (application amount)",
}


def file_info(path):
    before = path.stat()
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        columns = dict.fromkeys(next(csv.reader(stream)), "VARCHAR")
    return before, {"name": path.name, "bytes": before.st_size, "sha256": digest}, columns


def scan(connection, path, population):
    before, metadata, columns = file_info(path)
    if population == "funded":
        date = "try_strptime(issue_d, '%b-%Y')"
        amount, dti, employment = "loan_amnt", "dti", "emp_length"
        eligible = "coalesce(try_cast(funded_amnt AS DOUBLE) > 0, false)"
    else:
        date = 'try_cast("Application Date" AS DATE)'
        amount, dti, employment = '"Amount Requested"', '"Debt-To-Income Ratio"', '"Employment Length"'
        eligible = "true"
    # All interpolated SQL fragments are defined above. Paths and headers are bound parameters.
    cube = connection.execute(f"""
        WITH raw AS (
            SELECT year({date}) AS vintage, {eligible} AS eligible,
                   try_cast({amount} AS DOUBLE) AS amount_raw,
                   try_cast(rtrim(trim({dti}), '%') AS DOUBLE) AS dti_raw,
                   lower(trim({employment})) AS employment_raw
            FROM read_csv(?, columns = ?, header = true, auto_detect = false, null_padding = true)
        ), cleaned AS (
            SELECT vintage, eligible, amount_raw, dti_raw,
                   CASE WHEN amount_raw > 0 AND amount_raw <= 50000 THEN amount_raw END AS amount,
                   CASE WHEN dti_raw BETWEEN 0 AND 100 THEN dti_raw END AS dti,
                   CASE WHEN employment_raw = '< 1 year' THEN 0
                        WHEN employment_raw = '10+ years' THEN 10
                        ELSE try_cast(regexp_extract(employment_raw, '^([1-9]) years?$', 1) AS INTEGER)
                   END AS tenure
            FROM raw
        )
        SELECT vintage, eligible,
               CASE WHEN amount IS NULL THEN -1 WHEN amount < 5000 THEN 0
                    WHEN amount < 10000 THEN 1 WHEN amount < 15000 THEN 2
                    WHEN amount < 25000 THEN 3 ELSE 4 END AS amount_band,
               CASE WHEN dti IS NULL THEN -1 WHEN dti < 10 THEN 0 WHEN dti < 20 THEN 1
                    WHEN dti < 30 THEN 2 WHEN dti < 40 THEN 3 WHEN dti < 60 THEN 4 ELSE 5 END AS dti_band,
               CASE WHEN tenure IS NULL THEN -1 WHEN tenure = 0 THEN 0 WHEN tenure < 3 THEN 1
                    WHEN tenure < 5 THEN 2 WHEN tenure < 10 THEN 3 ELSE 4 END AS tenure_band,
               count(*) AS rows, sum(amount) AS amount_sum, sum(dti) AS dti_sum,
               count(*) FILTER (WHERE amount_raw IS NOT NULL AND amount IS NULL) AS amount_outside,
               count(*) FILTER (WHERE dti_raw IS NOT NULL AND dti IS NULL) AS dti_outside
        FROM cleaned GROUP BY ALL
    """, [str(path), columns]).fetchdf()
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise RuntimeError(f"Input changed while reading {path}")
    in_window = cube["vintage"].between(*POLICY["years"]).fillna(False)
    selected = in_window & cube["eligible"]
    metadata.update({
        "csv_records": int(cube["rows"].sum()),
        "undated_records": int(cube.loc[cube["vintage"].isna(), "rows"].sum()),
        "outside_vintage_window": int(cube.loc[cube["vintage"].notna() & ~in_window, "rows"].sum()),
        "nonpositive_or_missing_funded_amount_in_window": int(cube.loc[in_window & ~cube["eligible"], "rows"].sum()),
        "included_records": int(cube.loc[selected, "rows"].sum()),
    })
    return cube.loc[selected].assign(population=population), metadata


def cohort_summary(cube):
    def summarize(group):
        row_count = group["rows"].sum()
        amount_count = group.loc[group["amount_band"] >= 0, "rows"].sum()
        dti_count = group.loc[group["dti_band"] >= 0, "rows"].sum()
        tenure_count = group.loc[group["tenure_band"] >= 0, "rows"].sum()
        return pd.Series({
            "records": row_count,
            "amount_valid_share": amount_count / row_count,
            "amount_outside_share": group["amount_outside"].sum() / row_count,
            "amount_mean_usd": group["amount_sum"].sum() / amount_count if amount_count else float("nan"),
            "dti_valid_share": dti_count / row_count,
            "dti_outside_share": group["dti_outside"].sum() / row_count,
            "dti_mean_pct": group["dti_sum"].sum() / dti_count if dti_count else float("nan"),
            "dti_ge_40_share_of_valid": group.loc[group["dti_band"] >= 4, "rows"].sum() / dti_count if dti_count else float("nan"),
            "employment_valid_share": tenure_count / row_count,
            "employment_under_1y_share_of_valid": group.loc[group["tenure_band"] == 0, "rows"].sum() / tenure_count if tenure_count else float("nan"),
        })
    summary = cube.groupby(["vintage", "population"]).apply(summarize, include_groups=False).reset_index()
    summary["records"] = summary["records"].astype("int64")
    return summary


def support_summary(cube):
    results = []
    for year, group in cube.groupby("vintage"):
        # Use amount and DTI for overlap. Employment coding is checked separately.
        complete = group[(group["amount_band"] >= 0) & (group["dti_band"] >= 0)]
        cells = complete.pivot_table(index=["amount_band", "dti_band"], columns="population",
                                     values="rows", aggfunc="sum", fill_value=0)
        cells = cells.reindex(columns=["funded", "rejected"], fill_value=0)
        totals = cells.sum()
        if not (totals > 0).all():
            continue
        shares = cells / totals
        results.append({
            "vintage": int(year),
            "funded_valid_amount_dti": int(totals["funded"]),
            "rejected_valid_amount_dti": int(totals["rejected"]),
            "amount_dti_overlap": float(shares.min(axis=1).sum()),
            "rejected_share_in_thin_funded_cells": float(
                shares.loc[cells["funded"] < POLICY["thin_funded_cell_count"], "rejected"].sum()
            ),
            "rejected_share_in_empty_funded_cells": float(shares.loc[cells["funded"] == 0, "rejected"].sum()),
        })
    return pd.DataFrame(results)


def plot(summary, support, path):
    from matplotlib.figure import Figure
    from matplotlib.ticker import PercentFormatter, StrMethodFormatter

    figure = Figure(figsize=(11, 7), layout="constrained")
    axes = figure.subplots(2, 2, sharex=True).flatten()
    for axis, metric, title in zip(axes, ["amount_mean_usd", "dti_mean_pct", "dti_ge_40_share_of_valid"], [
        "Mean loan amount in range", "Mean DTI in range", "DTI of 40% or more, among valid values",
    ]):
        for population, frame in summary.groupby("population"):
            axis.plot(frame["vintage"], frame[metric], marker="o", label=population.title())
        axis.set_title(title, loc="left", fontsize=11)
        axis.grid(axis="y", alpha=0.2)
    axes[0].legend(frameon=False)
    axes[0].yaxis.set_major_formatter(StrMethodFormatter("${x:,.0f}"))
    axes[1].yaxis.set_major_formatter(PercentFormatter(xmax=100))
    axes[2].yaxis.set_major_formatter(PercentFormatter(xmax=1))
    axes[3].plot(support["vintage"], support["amount_dti_overlap"], color="#31695d", marker="o")
    axes[3].set_title("Funded/rejected overlap in amount × DTI bands", loc="left", fontsize=11)
    axes[3].set_ylim(0, 1)
    axes[3].yaxis.set_major_formatter(PercentFormatter(xmax=1))
    axes[3].grid(axis="y", alpha=0.2)
    axes[3].set_xticks(range(2008, 2019, 2))
    figure.suptitle("LendingClub funded loans and rejected applications, 2007–2018", fontsize=15)
    figure.savefig(path, dpi=150)


def log_run(uri, output, metadata, summary, support):
    import mlflow

    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment("lendingclub-applicant-populations")
    with mlflow.start_run(run_name="funded-vs-rejected-vintages") as run:
        mlflow.set_tag("analysis_type", "population_shift_diagnostic")
        mlflow.log_params({f"{name}_sha256": source["sha256"] for name, source in metadata["sources"].items()})
        mlflow.log_param("thin_funded_cell_count", POLICY["thin_funded_cell_count"])
        for name, group in summary.groupby("population"):
            mlflow.log_metric(f"{name}.records", int(group["records"].sum()))
            for row in group.itertuples():
                for metric in ("amount_mean_usd", "dti_mean_pct", "dti_ge_40_share_of_valid", "employment_valid_share", "dti_valid_share"):
                    mlflow.log_metric(f"{name}.{metric}", getattr(row, metric), step=int(row.vintage))
        for row in support.itertuples():
            for metric in ("amount_dti_overlap", "rejected_share_in_thin_funded_cells"):
                mlflow.log_metric(metric, getattr(row, metric), step=int(row.vintage))
        for artifact in ("method.json", "yearly_cohorts.csv", "yearly_support.csv", "population_comparison.png"):
            mlflow.log_artifact(str(output / artifact))
    print(f"MLflow run: {run.info.run_id}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accepted", type=Path, required=True)
    parser.add_argument("--rejected", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path(".mlflow-local/applicant-comparison"))
    parser.add_argument("--tracking-uri")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    cubes, sources = [], {}
    with duckdb.connect(config={"threads": "4", "memory_limit": "1GB"}) as connection:
        for path, population in ((args.accepted, "funded"), (args.rejected, "rejected")):
            print(f"Scanning {path.name}", flush=True)
            cube, sources[population] = scan(connection, path, population)
            cubes.append(cube)
    cube = pd.concat(cubes, ignore_index=True)
    summary, support = cohort_summary(cube), support_summary(cube)
    if support.empty:
        raise ValueError("No vintage has valid amount and DTI records from both populations")
    metadata = {"policy": POLICY, "sources": sources, "duckdb_version": duckdb.__version__}
    (args.output / "method.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    summary.to_csv(args.output / "yearly_cohorts.csv", index=False)
    support.to_csv(args.output / "yearly_support.csv", index=False)
    plot(summary, support, args.output / "population_comparison.png")
    print(f"Aggregate outputs: {args.output.resolve()}")
    if args.tracking_uri:
        log_run(args.tracking_uri, args.output, metadata, summary, support)


if __name__ == "__main__":
    main()
