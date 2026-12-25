"""Swappable ML Model Registry supporting active + shadow-mode scoring and instant rollback."""
from __future__ import annotations

import json
import os
import pickle
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

import pandas as pd

DEFAULT_MODEL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model_artifacts")


class CreditModelAdapter(ABC):
    """Unified contract implemented by every underwriting PD model."""

    @abstractmethod
    def predict_pd(self, application: Dict[str, Any]) -> float:
        """Return Probability of Default in [0.0, 1.0]."""


class SklearnPickleAdapter(CreditModelAdapter):
    """Adapter wrapping a scikit-learn/XGBoost model + preprocessor artifact pair."""

    def __init__(self, version: str, metadata: Dict[str, Any], model_dir: str = DEFAULT_MODEL_DIR):
        self.version = version
        self.metadata = metadata
        with open(os.path.join(model_dir, metadata["preprocessor_file"]), "rb") as f:
            self.preprocessor = pickle.load(f)
        with open(os.path.join(model_dir, metadata["artifact_file"]), "rb") as f:
            self.model = pickle.load(f)

    def predict_pd(self, application: Dict[str, Any]) -> float:
        df = pd.DataFrame([application])
        X_trans = self.preprocessor.transform(df)
        return float(self.model.predict_proba(X_trans)[0, 1])


class ModelRegistry:
    """Loads versioned model artifacts declared in model_manifest.json."""

    def __init__(self, model_dir: str = DEFAULT_MODEL_DIR):
        self.model_dir = model_dir
        manifest_path = os.path.join(model_dir, "model_manifest.json")
        with open(manifest_path, "r", encoding="utf-8") as f:
            self.manifest = json.load(f)
        self._cache: Dict[str, SklearnPickleAdapter] = {}

    @property
    def active_version(self) -> str:
        return os.getenv("ACTIVE_MODEL_VERSION") or self.manifest["active_model"]

    @property
    def shadow_version(self) -> Optional[str]:
        return self.manifest.get("shadow_model")

    def list_versions(self) -> List[str]:
        return list(self.manifest["models"].keys())

    def get(self, version: Optional[str] = None) -> SklearnPickleAdapter:
        key = version or self.active_version
        if key not in self.manifest["models"]:
            raise KeyError(f"Unknown model version '{key}'. Available: {self.list_versions()}")
        if key not in self._cache:
            self._cache[key] = SklearnPickleAdapter(key, self.manifest["models"][key], self.model_dir)
        return self._cache[key]

    def score_with_shadow(self, application: Dict[str, Any]) -> Dict[str, Any]:
        """Score with the active model and optionally compute a shadow model comparison."""
        active_ver = self.active_version
        active_pd = self.get(active_ver).predict_pd(application)
        result: Dict[str, Any] = {
            "model_version": active_ver,
            "predicted_pd": round(active_pd, 4),
        }
        shadow_ver = self.shadow_version
        if shadow_ver and shadow_ver != active_ver and shadow_ver in self.manifest["models"]:
            shadow_pd = self.get(shadow_ver).predict_pd(application)
            result["shadow_model_version"] = shadow_ver
            result["shadow_predicted_pd"] = round(shadow_pd, 4)
            result["shadow_delta"] = round(active_pd - shadow_pd, 4)
        return result


if __name__ == "__main__":
    reg = ModelRegistry()
    sample = {
        "loan_amnt": 15000,
        "term": " 36 months",
        "emp_length": "5 years",
        "home_ownership": "MORTGAGE",
        "annual_inc": 85000,
        "verification_status": "Source Verified",
        "purpose": "debt_consolidation",
        "addr_state": "CA",
        "dti": 14.5,
        "delinq_2yrs": 0,
        "fico_score": 730,
        "revol_bal": 10500,
        "revol_util": 28.0,
        "total_acc": 18,
    }
    print(json.dumps({"versions": reg.list_versions(), "comparison": reg.score_with_shadow(sample)}, indent=2))
