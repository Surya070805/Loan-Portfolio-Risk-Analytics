# Local MLflow underwriting demo

Run these PowerShell commands from the repository root. The tracker uses SQLite and
local artifact files inside the ignored `.mlflow-local` directory. It listens on
`127.0.0.1` and uses a separate demo registry. The demo reports raw model scores
for a synthetic application.

## 1. Install and start the tracker

Use a Python environment that already has DuckDB, pandas, NumPy, scikit-learn, and
XGBoost installed for the benchmark. The project-local virtual environment inherits
those dependencies and keeps the MLflow installation local to this project. Initial
installation needs access to PyPI.

```powershell
python -m venv --system-site-packages --without-pip .mlflow-local/venv
$env:UV_CACHE_DIR = Join-Path (Get-Location) '.mlflow-local/uv-cache'
uv pip install --python .mlflow-local/venv/Scripts/python.exe 'mlflow==3.7.0' 'sqlalchemy>=2.0,<2.1'
```

Start the server in a dedicated terminal. Keep it running while you work through the demo.

```powershell
& .\.mlflow-local\venv\Scripts\python.exe -m mlflow server --host 127.0.0.1 --port 5050 --workers 1 --backend-store-uri 'sqlite:///.mlflow-local/mlflow.db' --artifacts-destination .mlflow-local/artifacts
```

## 2. Track the benchmark and register its models

Use another terminal from the repository root. Run the benchmark once to create a
parent experiment run, child runs for three model families, and two registry versions.
Repeating the command creates new runs and version numbers, so use the versions
printed by the benchmark for the alias commands below.

```powershell
$mlPython = '.\.mlflow-local\venv\Scripts\python.exe'
$tracker = 'http://127.0.0.1:5050'
$env:PYTHONIOENCODING = 'utf-8'
& $mlPython -m lendingclub_credit_rag.benchmark_underwriting --tracking-uri $tracker --register-demo-models
```

Open [the local MLflow UI](http://127.0.0.1:5050). In **Experiments → lendingclub-underwriting**,
open the benchmark run and inspect `benchmark.json` under its artifacts. It records the
snapshot hash, cohort sizes, terminal outcome coverage, feature list, and evaluation
metrics. Select the `logistic` and `xgboost` runs and use **Compare** to see the model
parameters, `roc_auc`, `average_precision`, and `brier` side by side. The child runs also
log metrics from the separate calibration experiment. The demo registry bundles use
the raw estimators with their fitted preprocessing.

In **Models → lendingclub-underwriting-pd-demo**, open each version to inspect its source
run, `model_family` tag, and aliases. The benchmark creates version 1 for logistic
regression and version 2 for XGBoost on a fresh registry. The completed run in the
current local workspace uses logistic version 2 and XGBoost version 3 because the
first attempt stopped after registering version 1. Open the [completed benchmark run](http://127.0.0.1:5050/#/experiments/1/runs/70604e41ec5b4b5dab7d9508da2835f9)
and inspect `registry-demo.json` for the verified before, promotion, and rollback scores.

## 3. Observe shadow scoring

```powershell
$xgboostVersion = 3
$logisticVersion = 2
& $mlPython -m lendingclub_credit_rag.mlflow_registry_demo set-alias champion $xgboostVersion
& $mlPython -m lendingclub_credit_rag.mlflow_registry_demo set-alias challenger $logisticVersion
& $mlPython -m lendingclub_credit_rag.mlflow_registry_demo score
```

Set the variables to the versions printed by your benchmark if you are using a fresh registry.

The demo resolves aliases and downloads the exact numbered artifacts. The champion
provides `demo_score`. The challenger evaluates the same synthetic application and its
score appears separately in `shadow_demo_score`.

## 4. Promote the challenger and roll back

Record the current champion version before changing the alias. Move `champion` to
the logistic version to simulate a release. Refresh the model page after each change to see the
alias move in the registry.

```powershell
& $mlPython -m lendingclub_credit_rag.mlflow_registry_demo set-alias champion $logisticVersion
& $mlPython -m lendingclub_credit_rag.mlflow_registry_demo score
```

The demo evaluates the logistic version once while both aliases point to it. To roll back, move
`champion` to the recorded version and score again. Check that `model_version` and
`demo_score` match the values before promotion.

```powershell
& $mlPython -m lendingclub_credit_rag.mlflow_registry_demo set-alias champion $xgboostVersion
& $mlPython -m lendingclub_credit_rag.mlflow_registry_demo score
```

The demo resolves aliases on each CLI invocation so the update is immediately visible.
For a deployed service, record the immutable version with each release and each
prediction. Deploy and health-check that version explicitly when promoting or rolling back.
