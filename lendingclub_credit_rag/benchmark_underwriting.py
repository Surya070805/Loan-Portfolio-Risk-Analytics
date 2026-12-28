"""Compare credit models on later loan vintages without writing serving artifacts."""

import argparse
import hashlib
import json
from importlib.metadata import version
from pathlib import Path

import duckdb
import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from xgboost import XGBClassifier


NUMERIC = [
    "loan_amnt", "annual_inc", "dti", "delinq_2yrs", "fico_score",
    "revol_bal", "revol_util", "total_acc",
]
CATEGORICAL = ["term", "emp_length", "home_ownership", "verification_status", "purpose"]
FEATURES = NUMERIC + CATEGORICAL
SEED = 42
# Earlier terminal outcomes come from the same retrospective extract as the holdout.
COHORTS = {"train": (2015, 2016, 60_000), "calibration": (2017, 2017, 30_000),
           "test": (2018, 2018, 60_000)}


def load_data(path):
    with duckdb.connect(config={"threads": "1"}) as connection:
        coverage = connection.execute(
            """
            SELECT issue_year, count(*) AS total_loans,
                   count(*) FILTER (WHERE is_matured = 1) AS terminal_loans
            FROM read_parquet(?)
            WHERE issue_year BETWEEN 2015 AND 2018
            GROUP BY issue_year ORDER BY issue_year
            """,
            [str(path)],
        ).fetchdf()
        samples = {}
        for name, (start, end, size) in COHORTS.items():
            samples[name] = connection.execute(
                f"""
                SELECT {', '.join(FEATURES)}, is_default FROM (
                    SELECT * FROM read_parquet(?)
                    WHERE issue_year BETWEEN ? AND ?
                      AND is_matured = 1 AND is_default IN (0, 1)
                      AND fico_score IS NOT NULL AND annual_inc IS NOT NULL
                      AND dti IS NOT NULL
                ) USING SAMPLE {size} (reservoir, {SEED})
                """,
                [str(path), start, end],
            ).fetchdf()
            if samples[name]["is_default"].nunique() != 2:
                raise ValueError(f"The {name} cohort must contain both outcome classes")
    return coverage.to_dict(orient="records"), samples


def metrics(labels, predictions):
    return {
        "roc_auc": roc_auc_score(labels, predictions),
        "average_precision": average_precision_score(labels, predictions),
        "brier": brier_score_loss(labels, predictions),
        "mean_score": float(np.mean(predictions)),
    }


def score_logits(probabilities):
    clipped = np.clip(probabilities, 1e-6, 1 - 1e-6)
    return np.log(clipped / (1 - clipped)).reshape(-1, 1)


def benchmark(samples):
    train, calibration, test = (samples[name] for name in COHORTS)
    preprocessing = ColumnTransformer([
        ("numeric", make_pipeline(SimpleImputer(strategy="median"), StandardScaler()), NUMERIC),
        ("categorical", make_pipeline(
            SimpleImputer(strategy="constant", fill_value="Missing"),
            OneHotEncoder(handle_unknown="ignore", sparse_output=False),
        ), CATEGORICAL),
    ])
    train_inputs = preprocessing.fit_transform(train[FEATURES])
    calibration_inputs = preprocessing.transform(calibration[FEATURES])
    test_inputs = preprocessing.transform(test[FEATURES])
    train_labels, calibration_labels, test_labels = (
        data["is_default"] for data in (train, calibration, test)
    )
    models = {
        "logistic": LogisticRegression(max_iter=1000, random_state=SEED),
        "balanced_logistic": LogisticRegression(
            max_iter=1000, class_weight="balanced", random_state=SEED,
        ),
        "xgboost": XGBClassifier(
            n_estimators=150, max_depth=4, learning_rate=0.07, subsample=0.85,
            colsample_bytree=0.85, random_state=SEED, eval_metric="logloss", n_jobs=4,
        ),
    }
    results = {
        "training_base_rate": metrics(test_labels, np.full(len(test), train_labels.mean())),
    }
    for name, model in models.items():
        model.fit(train_inputs, train_labels)
        calibration_scores = model.predict_proba(calibration_inputs)[:, 1]
        test_scores = model.predict_proba(test_inputs)[:, 1]
        calibrator = LogisticRegression().fit(score_logits(calibration_scores), calibration_labels)
        calibrated_scores = calibrator.predict_proba(score_logits(test_scores))[:, 1]
        results[name] = metrics(test_labels, test_scores)
        results[f"{name}_calibrated"] = metrics(test_labels, calibrated_scores)
    return results, preprocessing, models


def log_experiment(uri, experiment_name, report, preprocessing, models, register_models):
    try:
        import mlflow
    except ModuleNotFoundError as exc:
        if exc.name != "mlflow":
            raise
        raise SystemExit('Install the local tracker with python -m pip install "mlflow==3.7.0"') from exc

    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment(experiment_name)
    with mlflow.start_run(run_name="underwriting-vintage-benchmark") as benchmark_run:
        mlflow.set_tag("evaluation_scope", report["evaluation_scope"])
        mlflow.log_params({"data_sha256": report["data_sha256"], "seed": report["seed"]})
        mlflow.log_metrics({
            f"{model}.{metric}": value
            for model, results in report["models"].items() for metric, value in results.items()
        })
        mlflow.log_dict(report, "benchmark.json")
        for name, model in models.items():
            with mlflow.start_run(run_name=name, nested=True):
                mlflow.set_tag("model_family", name)
                mlflow.log_params(model.get_params())
                mlflow.log_metrics(report["models"][name])
                mlflow.log_metrics({
                    f"calibrated_{metric}": value
                    for metric, value in report["models"][f"{name}_calibrated"].items()
                })
                if register_models and name in ("logistic", "xgboost"):
                    register_demo_model(name, preprocessing, model)
    print(f"MLflow benchmark run: {benchmark_run.info.run_id}")


def register_demo_model(name, preprocessing, model):
    import mlflow.sklearn
    from mlflow.models import infer_signature

    from lendingclub_credit_rag.mlflow_registry_demo import DEMO_MODEL_NAME, sample_application

    bundle = make_pipeline(preprocessing, model)
    sample = sample_application()
    signature = infer_signature(sample, bundle.predict_proba(sample))
    logged = mlflow.sklearn.log_model(
        sk_model=bundle,
        name="underwriting-score",
        signature=signature,
        input_example=sample,
        pyfunc_predict_fn="predict_proba",
    )
    registered = mlflow.register_model(logged.model_uri, DEMO_MODEL_NAME, tags={
        "model_family": name,
        "score_kind": "uncalibrated_demo",
    })
    print(f"Registered {name}: {registered.name} version {registered.version}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("gold/vw_loans.parquet"))
    parser.add_argument("--tracking-uri", help="Optional MLflow tracking server URI")
    parser.add_argument("--experiment", default="lendingclub-underwriting")
    parser.add_argument("--register-demo-models", action="store_true",
                        help="Register fitted logistic and XGBoost bundles in the demo registry")
    args = parser.parse_args()
    if args.register_demo_models and not args.tracking_uri:
        parser.error("--register-demo-models requires --tracking-uri")
    if not args.data.is_file():
        parser.error(f"Parquet snapshot does not exist: {args.data}")
    with args.data.open("rb") as stream:
        data_sha256 = hashlib.file_digest(stream, "sha256").hexdigest()

    coverage, samples = load_data(args.data)
    results, preprocessing, models = benchmark(samples)
    report = {
        "evaluation_scope": "Retrospective terminal funded loans grouped by origination vintage",
        "data_sha256": data_sha256,
        "seed": SEED,
        "versions": {name: version(name) for name in ("duckdb", "scikit-learn", "xgboost")},
        "features": FEATURES,
        "coverage": coverage,
        "cohorts": {
            name: {"years": COHORTS[name][:2], "rows": len(df), "observed_rate": df["is_default"].mean()}
            for name, df in samples.items()
        },
        "models": results,
    }
    print(json.dumps(report, indent=2, allow_nan=False))
    if args.tracking_uri:
        log_experiment(args.tracking_uri, args.experiment, report, preprocessing, models,
                       args.register_demo_models)


if __name__ == "__main__":
    main()
