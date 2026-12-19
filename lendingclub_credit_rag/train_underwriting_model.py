import duckdb
import pandas as pd
import numpy as np
import pickle
import os
import sys

sys.stdout.reconfigure(encoding='utf-8')

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARQUET_PATH = os.path.join(ROOT_DIR, "gold", "vw_loans.parquet").replace("\\", "/")

print("Loading matured loan data from gold/vw_loans.parquet...")
con = duckdb.connect()

# Query clean applicant-time features on matured loans (zero post-origination leakage)
query = f"""
SELECT 
    loan_amnt,
    term,
    emp_length,
    home_ownership,
    annual_inc,
    verification_status,
    purpose,
    addr_state,
    dti,
    delinq_2yrs,
    fico_score,
    revol_bal,
    revol_util,
    total_acc,
    is_default
FROM read_parquet('{PARQUET_PATH}')
WHERE is_matured = 1
  AND is_default IS NOT NULL
  AND fico_score IS NOT NULL 
  AND annual_inc IS NOT NULL
  AND dti IS NOT NULL
USING SAMPLE 100000 (reservoir, 42);
"""

df = con.execute(query).df()
print(f"Sampled {len(df):,} records for model training.")
print(f"Default rate: {df['is_default'].mean():.2%}")

# Preprocessing
from sklearn.model_selection import train_test_split
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, brier_score_loss, classification_report
import xgboost as xgb

X = df.drop(columns=['is_default'])
y = df['is_default']

numeric_features = ['loan_amnt', 'annual_inc', 'dti', 'delinq_2yrs', 'fico_score', 'revol_bal', 'revol_util', 'total_acc']
categorical_features = ['term', 'emp_length', 'home_ownership', 'verification_status', 'purpose']

preprocessor = ColumnTransformer(
    transformers=[
        ('num', Pipeline([
            ('imputer', SimpleImputer(strategy='median')),
            ('scaler', StandardScaler())
        ]), numeric_features),
        ('cat', Pipeline([
            ('imputer', SimpleImputer(strategy='constant', fill_value='Missing')),
            ('encoder', OneHotEncoder(handle_unknown='ignore', sparse_output=False))
        ]), categorical_features)
    ]
)

X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)

print("Fitting preprocessor...")
X_train_proc = preprocessor.fit_transform(X_train)
X_test_proc = preprocessor.transform(X_test)

print("Training calibrated credit risk model (XGBoost)...")
model = xgb.XGBClassifier(
    n_estimators=150,
    max_depth=4,
    learning_rate=0.07,
    subsample=0.85,
    colsample_bytree=0.85,
    random_state=42,
    eval_metric='logloss',
    n_jobs=4
)
model.fit(X_train_proc, y_train)

# Evaluate
preds_proba = model.predict_proba(X_test_proc)[:, 1]
auc = roc_auc_score(y_test, preds_proba)
brier = brier_score_loss(y_test, preds_proba)
print(f"Model AUC: {auc:.4f}")
print(f"Brier Score (Calibration): {brier:.4f}")

# Save artifacts
artifact_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model_artifacts")
os.makedirs(artifact_dir, exist_ok=True)

with open(os.path.join(artifact_dir, "preprocessor.pkl"), "wb") as f:
    pickle.dump(preprocessor, f)

with open(os.path.join(artifact_dir, "xgb_credit_model.pkl"), "wb") as f:
    pickle.dump(model, f)

# Also train a scorecard-style logistic regression for direct interpretable odds
log_model = LogisticRegression(max_iter=1000, class_weight='balanced', random_state=42)
log_model.fit(X_train_proc, y_train)
with open(os.path.join(artifact_dir, "scorecard_model.pkl"), "wb") as f:
    pickle.dump(log_model, f)

print(f"✅ Model artifacts saved to {artifact_dir} successfully!")
