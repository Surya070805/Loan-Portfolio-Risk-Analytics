"""Replay underwriting policies and test reject-informed reweighting on approved inputs."""

import argparse
import hashlib
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from sklearn.base import clone

from lendingclub_credit_rag.benchmark_underwriting import COHORTS, FEATURES, benchmark, load_data, metrics
from lendingclub_credit_rag.compare_applicant_populations import POLICY, scan
from lendingclub_credit_rag.review_policy import POLICY_VERSION, classify_decision, decision_stage

GOLD = Path("gold/vw_loans.parquet")
APPROVED_GOLD = "41f05b209626cb59dd219dc984d137ebac08341eafd963beff8105e57cdbb079"
APPROVED_REJECTED = "07eb8468d55340d8ca4145c3e3c2e2d3e25ff83c44e432a825729ee6c99c4d45"
STAGES = ("APPROVED", "MANUAL_REVIEW", "DECLINED")
CAPS = (2, 5, 10)


def training_weights(train, rejected):
    amount = train.loan_amnt.to_numpy()
    dti = train.dti.to_numpy()
    valid = (amount > 0) & (amount <= 50000) & (dti >= 0) & (dti <= 100)
    cells = pd.MultiIndex.from_arrays([
        np.where(valid, np.searchsorted(POLICY["amount_band_upper_edges_exclusive"], amount, side="right"), -1),
        np.where(valid, np.searchsorted(POLICY["dti_band_upper_edges_exclusive"], dti, side="right"), -1),
    ], names=["amount_band", "dti_band"])
    first, last, _ = COHORTS["train"]
    target = rejected[rejected.vintage.between(first, last)]
    valid_target = target[(target.amount_band >= 0) & (target.dti_band >= 0)]
    counts = pd.DataFrame({
        "funded_train": cells[valid].value_counts(),
        "rejected_train_vintages": valid_target.groupby(["amount_band", "dti_band"]).rows.sum(),
    }).fillna(0).astype(int)
    supported = (counts.funded_train >= POLICY["thin_funded_cell_count"]) & (counts.rejected_train_vintages > 0)
    common = counts.loc[supported]
    if common.empty:
        raise ValueError("No shared amount/DTI cells satisfy the minimum training count")
    density_ratio = ((common.rejected_train_vintages / common.rejected_train_vintages.sum())
                     / (common.funded_train / common.funded_train.sum()))
    counts["supported"] = supported
    counts["density_ratio"] = density_ratio
    ratios = density_ratio.reindex(cells).fillna(0).to_numpy()
    coverage = {
        "rejected_rows": int(target.rows.sum()),
        "rejected_with_valid_fields": int(valid_target.rows.sum()),
        "rejected_in_supported_cells": int(common.rejected_train_vintages.sum()),
        "funded_train_rows": len(train),
        "funded_train_in_supported_cells": int(common.funded_train.sum()),
    }
    return ratios, counts, coverage


def policy_stages(scores, cohort):
    return np.array([
        decision_stage(classify_decision(score, fico, dti)[1])
        for score, fico, dti in zip(scores, cohort.fico_score, cohort.dti)
    ])


def swap_set(cohort, champion, challenger, comparison):
    base = policy_stages(champion, cohort)
    candidate = policy_stages(challenger, cohort)
    outcomes = cohort.is_default.to_numpy()
    rows = []
    for old in STAGES:
        for new in STAGES:
            selected = (base == old) & (candidate == new)
            count = int(selected.sum())
            adverse = int(outcomes[selected].sum())
            rows.append(dict(comparison=comparison, champion=old, challenger=new, rows=count,
                             observed_adverse=adverse, observed_adverse_share=adverse / count if count else None))
    return rows


def run(output, rejected_path):
    with GOLD.open("rb") as stream:
        gold_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    if gold_hash != APPROVED_GOLD or rejected_path.name != "rejected_2007_to_2018Q4.csv":
        raise ValueError("Use the verified 2007–2018Q4 project inputs")
    with duckdb.connect(config={"threads": "4", "memory_limit": "1GB"}) as connection:
        rejected, source = scan(connection, rejected_path, "rejected")
    if source["sha256"] != APPROVED_REJECTED:
        raise ValueError("Rejected CSV fingerprint differs from the approved extract")
    coverage, samples = load_data(GOLD)
    train, validation, test = (samples[key] for key in COHORTS)
    _, prep, models = benchmark(samples)
    inputs = {key: prep.transform(df[FEATURES]) for key, df in samples.items()}
    ratios, cells, support = training_weights(train, rejected)
    report = {
        "policy_version": POLICY_VERSION, "approved_gold_sha256": gold_hash, "rejected_source": source,
        "cohort_coverage": coverage, "cohorts": COHORTS, "support": support,
        "scope": "Retrospective funded outcomes. Rejected rows contribute only 2015–2016 target frequencies.",
        "swap_scores": "Raw model scores replayed under the same illustrative policy.",
        "holdout_adverse_prevalence": float(test.is_default.mean()), "models": {},
    }
    swaps = []
    supported = ratios > 0
    champion = models["xgboost"].predict_proba(inputs["test"])[:, 1]
    for family in ("xgboost", "logistic", "balanced_logistic"):
        model = models[family]
        baseline = model.predict_proba(inputs["test"])[:, 1]
        if family != "xgboost":
            swaps.extend(swap_set(test, champion, baseline, f"xgboost_vs_{family}"))
        report["models"][family] = {"funded_only": metrics(test.is_default, baseline)}
        if family == "balanced_logistic":
            continue
        control = clone(model).fit(inputs["train"][supported], train.is_default.to_numpy()[supported])
        report["models"][family]["support_only"] = metrics(
            test.is_default, control.predict_proba(inputs["test"])[:, 1])
        candidates = {}
        for cap in CAPS:
            weights = np.minimum(ratios[supported], cap)
            weights = weights / weights.mean()
            fitted = clone(model).fit(inputs["train"][supported], train.is_default.to_numpy()[supported],
                                      sample_weight=weights)
            val_scores = fitted.predict_proba(inputs["calibration"])[:, 1]
            validation_metrics = metrics(validation.is_default, val_scores)
            candidates[cap] = (validation_metrics["brier"], fitted)
            report["models"][family][f"cap_{cap}_validation"] = {
                **validation_metrics,
                "effective_sample_size": float(weights.sum() ** 2 / np.square(weights).sum()),
            }
        chosen = min(candidates, key=lambda cap: candidates[cap][0])
        scores = candidates[chosen][1].predict_proba(inputs["test"])[:, 1]
        report["models"][family]["selected_reweighted"] = {"cap": chosen, **metrics(test.is_default, scores)}
        swaps.extend(swap_set(test, baseline, scores, f"{family}_funded_vs_reweighted"))
    output.mkdir(parents=True, exist_ok=True)
    cells.to_csv(output / "support_cells.csv")
    pd.DataFrame(swaps).to_csv(output / "swap_set.csv", index=False)
    (output / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")


def log_results(output, uri):
    import mlflow

    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment("lendingclub-reject-inference")
    with mlflow.start_run(run_name="supported-clipped-reweighting") as run_info:
        mlflow.log_params({
            "gold_sha256": report["approved_gold_sha256"],
            "rejected_sha256": report["rejected_source"]["sha256"],
            "policy_version": report["policy_version"],
            "selection_metric": "2017 Brier score",
        })
        mlflow.log_metrics(report["support"])
        for family, variants in report["models"].items():
            for variant, values in variants.items():
                mlflow.log_metrics({f"{family}.{variant}.{key}": value for key, value in values.items()})
        for filename in ("report.json", "swap_set.csv", "support_cells.csv"):
            mlflow.log_artifact(str(output / filename))
    print(f"MLflow run: {run_info.info.run_id}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rejected", type=Path, help="Verified rejected_2007_to_2018Q4.csv")
    parser.add_argument("--output", type=Path, default=Path(".mlflow-local/reject-inference"))
    parser.add_argument("--tracking-uri")
    args = parser.parse_args()
    if args.rejected:
        run(args.output, args.rejected)
    elif not args.tracking_uri:
        parser.error("Provide --rejected to run or --tracking-uri to log existing results")
    if args.tracking_uri:
        log_results(args.output, args.tracking_uri)


if __name__ == "__main__":
    main()
