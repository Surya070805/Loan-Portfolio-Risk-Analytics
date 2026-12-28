"""Score a synthetic application using champion and challenger MLflow versions."""

import argparse
import json

import mlflow
import pandas as pd
from mlflow import MlflowClient


DEMO_MODEL_NAME = "lendingclub-underwriting-pd-demo"


def sample_application():
    return pd.DataFrame([{
        "loan_amnt": 15000.0,
        "annual_inc": 85000.0,
        "dti": 14.5,
        "delinq_2yrs": 0.0,
        "fico_score": 730.0,
        "revol_bal": 10500.0,
        "revol_util": 28.0,
        "total_acc": 18.0,
        "term": " 36 months",
        "emp_length": "5 years",
        "home_ownership": "MORTGAGE",
        "verification_status": "Source Verified",
        "purpose": "debt_consolidation",
    }])


def score(client):
    application = sample_application()
    champion = client.get_model_version_by_alias(DEMO_MODEL_NAME, "champion")
    challenger = client.get_model_version_by_alias(DEMO_MODEL_NAME, "challenger")
    champion_model = mlflow.pyfunc.load_model(f"models:/{DEMO_MODEL_NAME}/{champion.version}")
    score = float(champion_model.predict(application)[0, 1])
    result = {
        "model_version": int(champion.version),
        "model_family": champion.tags["model_family"],
        "demo_score": score,
    }
    # Promotion can temporarily leave both aliases on the same immutable version.
    if challenger.version != champion.version:
        shadow_model = mlflow.pyfunc.load_model(f"models:/{DEMO_MODEL_NAME}/{challenger.version}")
        shadow_score = float(shadow_model.predict(application)[0, 1])
        result.update({
            "shadow_model_version": int(challenger.version),
            "shadow_model_family": challenger.tags["model_family"],
            "shadow_demo_score": shadow_score,
            "champion_minus_shadow": score - shadow_score,
        })
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tracking-uri", default="http://127.0.0.1:5050")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("score", help="Resolve current aliases and score both versions")
    set_alias = commands.add_parser("set-alias", help="Assign a demo alias to a version")
    set_alias.add_argument("alias", choices=("champion", "challenger"))
    set_alias.add_argument("version", type=int)
    args = parser.parse_args()

    mlflow.set_tracking_uri(args.tracking_uri)
    client = MlflowClient()
    if args.command == "set-alias":
        client.set_registered_model_alias(DEMO_MODEL_NAME, args.alias, str(args.version))
        print(f"{DEMO_MODEL_NAME}@{args.alias} -> version {args.version}")
    else:
        print(json.dumps(score(client), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
