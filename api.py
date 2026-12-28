"""FastAPI REST service exposing LendingClub Underwriting ML, Hybrid RAG, ECOA Notices & Telemetry."""
import os
import hashlib
import json
import logging
import pickle
import re
import time
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from typing import TYPE_CHECKING, List, Literal, Optional

import pandas as pd
import numpy as np
from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field
from scipy.special import expit

from lendingclub_credit_rag import telemetry
from lendingclub_credit_rag.review_policy import (
    POLICY_VERSION, classify_decision as _classify_decision, decision_stage,
)

if TYPE_CHECKING:
    from lendingclub_credit_rag.llm_pipeline import CreditPolicyLLMPipeline

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_DIR = os.path.join(BASE_DIR, "lendingclub_credit_rag", "model_artifacts")

app = FastAPI(
    title="LendingClub Credit Intelligence API",
    version="1.0.0",
    description="REST API for leakage-free XGBoost PD underwriting, Hybrid SEC/CFPB Policy RAG, grounding audits, and SQLite telemetry.",
)

_TRACE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


@app.middleware("http")
async def attach_trace_id(request: Request, call_next):
    incoming = (request.headers.get("x-request-id") or "").strip()
    trace_id = incoming if _TRACE_ID_RE.match(incoming) else str(uuid.uuid4())
    request.state.trace_id = trace_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = trace_id
    return response


@lru_cache(maxsize=1)
def get_ml_artifacts():
    with open(os.path.join(MODEL_DIR, "preprocessor.pkl"), "rb") as f:
        preprocessor = pickle.load(f)
    with open(os.path.join(MODEL_DIR, "xgb_credit_model.pkl"), "rb") as f:
        xgb_model = pickle.load(f)
    return preprocessor, xgb_model


@lru_cache(maxsize=1)
def get_rag_pipeline() -> "CreditPolicyLLMPipeline":
    from lendingclub_credit_rag.llm_pipeline import CreditPolicyLLMPipeline

    return CreditPolicyLLMPipeline()


class LoanApplication(BaseModel):
    loan_amnt: float = Field(gt=0, le=50000, examples=[15000])
    term: str = Field(default=" 36 months", examples=[" 36 months"])
    emp_length: str = Field(default="5 years", examples=["5 years"])
    home_ownership: str = Field(default="MORTGAGE", examples=["MORTGAGE"])
    annual_inc: float = Field(gt=0, examples=[85000])
    verification_status: str = Field(default="Source Verified", examples=["Source Verified"])
    purpose: str = Field(default="debt_consolidation", examples=["debt_consolidation"])
    addr_state: str = Field(default="CA", min_length=2, max_length=2, examples=["CA"])
    dti: float = Field(ge=0, le=100, examples=[14.5])
    delinq_2yrs: int = Field(default=0, ge=0, le=30, examples=[0])
    fico_score: float = Field(ge=300, le=850, examples=[730])
    revol_bal: float = Field(default=10000, ge=0, examples=[10500])
    revol_util: float = Field(default=30.0, ge=0, le=200, examples=[28.0])
    total_acc: int = Field(default=18, ge=1, le=200, examples=[18])


class IntakeApplication(BaseModel):
    channel: Literal["DIRECT_CUSTOMER", "BROKER_PARTNER"]
    loan_amnt: float = Field(ge=1000, le=40000)
    term: Literal[36, 60]
    purpose: Literal["debt_consolidation", "credit_card", "home_improvement", "major_purchase", "small_business"]
    annual_inc: float = Field(gt=0)
    emp_length: str
    home_ownership: Literal["RENT", "MORTGAGE", "OWN"]
    dti: float = Field(ge=0, le=100)
    fico_range_low: int = Field(ge=300, le=850)
    delinq_2yrs: int = Field(ge=0, le=100)
    inq_last_6mths: int = Field(ge=0, le=100)
    open_acc: int = Field(ge=0, le=200)
    pub_rec: int = Field(ge=0, le=100)
    revol_bal: float = Field(ge=0)
    revol_util: float = Field(ge=0, le=200)
    total_acc: int = Field(ge=1, le=200)


class PolicyQueryRequest(BaseModel):
    query: str = Field(min_length=3, examples=["What was the minimum FICO score required for loan approval?"])
    period_filter: str = Field(default="All Periods", examples=["All Periods"])
    top_k: int = Field(default=4, ge=1, le=8)
    provider: Literal["offline", "gemini", "openai"] = Field(default="offline")
    api_key: Optional[str] = Field(default="")


class AdverseActionRequest(BaseModel):
    applicant_name: str = Field(min_length=1, examples=["Alex J. Taylor"])
    applicant_address: str = Field(min_length=1, examples=["1248 Market Street, San Francisco, CA 94103"])
    cra_name: str = Field(default="TransUnion LLC")
    fico_score: int = Field(ge=300, le=850, examples=[615])
    reasons: List[str] = Field(min_length=1, max_length=4, examples=[["Debt-to-income ratio exceeds 35%"]])


@lru_cache(maxsize=1)
def get_review_challenger():
    with open(os.path.join(MODEL_DIR, "review_logistic.json"), encoding="utf-8") as stream:
        artifact = json.load(stream)
    with open(os.path.join(MODEL_DIR, "preprocessor.pkl"), "rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != artifact["preprocessor_sha256"]:
        raise ValueError("Review challenger requires the preprocessor used at training")
    return artifact


def logistic_probability(transformed):
    model = get_review_challenger()
    probability = float(expit(np.asarray(transformed)[0] @ model["coefficients"] + model["intercept"]))
    return model["version"], probability


@app.post("/score")
def score_intake(payload: IntakeApplication):
    """Stage 1 scoring contract with logistic regression as the intake champion."""
    features = payload.model_dump(exclude={"channel", "fico_range_low", "inq_last_6mths", "open_acc", "pub_rec"})
    features.update(
        term=f" {payload.term} months",
        fico_score=payload.fico_range_low,
        verification_status="Not Verified",
    )
    preprocessor, xgb_model = get_ml_artifacts()
    transformed = preprocessor.transform(pd.DataFrame([features]))
    _, lr_score = logistic_probability(transformed)
    xgb_score = float(xgb_model.predict_proba(transformed)[0, 1])
    lr_stage = decision_stage(_classify_decision(lr_score, payload.fico_range_low, payload.dti)[1])
    xgb_stage = decision_stage(_classify_decision(xgb_score, payload.fico_range_low, payload.dti)[1])
    swap = "NO_SWAP"
    if lr_stage != xgb_stage:
        if xgb_stage == "APPROVED":
            swap = "SWAP_IN"
        elif lr_stage == "APPROVED":
            swap = "SWAP_OUT"
        else:
            swap = "OTHER_DISAGREEMENT"
    route = "MANUAL_REVIEW"
    if swap == "NO_SWAP":
        route = {"APPROVED": "AUTO_APPROVE", "DECLINED": "AUTO_REJECT"}.get(lr_stage, route)
    return {"lr_score": lr_score, "xgb_score": xgb_score, "swap_type": swap, "routing_decision": route}


@app.get("/health")
def health_check():
    preprocessor, xgb_model = get_ml_artifacts()
    rag = get_rag_pipeline()
    return {
        "status": "ok",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "ml_ready": preprocessor is not None and xgb_model is not None,
        "chromadb_vectors": rag.collection.count(),
        "lakehouse_total_loans": rag.lh_stats.get("total_rows", 0),
    }


@app.post("/predict")
def predict_default_risk(payload: LoanApplication, request: Request):
    trace_id = getattr(request.state, "trace_id", str(uuid.uuid4()))
    t_start = time.perf_counter()
    try:
        preprocessor, xgb_model = get_ml_artifacts()
        df = pd.DataFrame([payload.model_dump()])
        X_trans = preprocessor.transform(df)
        pd_prob = float(xgb_model.predict_proba(X_trans)[0, 1])
        grade, decision = _classify_decision(pd_prob, payload.fico_score, payload.dti)
        comparison = {
            "policy_version": POLICY_VERSION,
            "champion": {
                "version": "xgboost_v1",
                "score": pd_prob,
                "stage": decision_stage(decision),
            },
            "challenger": None,
        }
        try:
            challenger_version, challenger_score = logistic_probability(X_trans)
            _, challenger_decision = _classify_decision(challenger_score, payload.fico_score, payload.dti)
            comparison["challenger"] = {
                "version": challenger_version,
                "score": challenger_score,
                "stage": decision_stage(challenger_decision),
            }
        except Exception:
            logging.getLogger(__name__).exception("Underwriting challenger unavailable")

        risk_factors = []
        if payload.dti > 30:
            risk_factors.append(f"High Debt-to-Income Ratio ({payload.dti:.1f}%)")
        if payload.fico_score < 660:
            risk_factors.append(f"Sub-prime FICO Credit Score ({payload.fico_score:.0f})")
        if payload.revol_util > 60:
            risk_factors.append(f"Elevated Credit Line Utilization ({payload.revol_util:.0f}%)")
        if payload.delinq_2yrs > 0:
            risk_factors.append(f"Recent Delinquencies ({payload.delinq_2yrs} in past 24 months)")
        if payload.loan_amnt > payload.annual_inc * 0.35:
            risk_factors.append(f"Loan-to-Income Exposure ({payload.loan_amnt / payload.annual_inc:.1%})")

        latency_ms = (time.perf_counter() - t_start) * 1000.0
        req_id = telemetry.log_event(
            request_id=trace_id,
            module="underwriting_ml",
            endpoint="/predict",
            status="success",
            provider="xgboost",
            query_summary=f"FICO={payload.fico_score}, DTI={payload.dti}, Amt={payload.loan_amnt}, State={payload.addr_state}",
            total_ms=latency_ms,
            predicted_pd=pd_prob,
            decision=decision,
        )
        return {
            "request_id": req_id,
            "trace_id": trace_id,
            "predicted_pd": round(pd_prob, 4),
            "risk_grade": grade,
            "decision": decision,
            "comparison": comparison,
            "risk_factors": risk_factors,
            "latency_ms": round(latency_ms, 2),
        }
    except Exception as exc:
        latency_ms = (time.perf_counter() - t_start) * 1000.0
        telemetry.log_event(
            request_id=trace_id,
            module="underwriting_ml",
            endpoint="/predict",
            status="error",
            provider="xgboost",
            query_summary=f"FICO={payload.fico_score}, DTI={payload.dti}",
            total_ms=latency_ms,
            error_message=str(exc),
        )
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/policy-query")
def query_credit_policy(payload: PolicyQueryRequest):
    try:
        rag = get_rag_pipeline()
        result = rag.run_query(
            payload.query,
            period_filter=payload.period_filter,
            top_k=payload.top_k,
            provider=payload.provider,
            api_key=payload.api_key or "",
            endpoint="/policy-query",
        )
        return {
            "request_id": result["request_id"],
            "analysis": result["analysis"].model_dump(),
            "grounding": result["grounding"].model_dump(),
            "metrics": result["metrics"],
            "citations_count": len(result["chunks"]),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/adverse-action")
def generate_adverse_action(payload: AdverseActionRequest):
    t_start = time.perf_counter()
    notice_date = datetime.now(timezone.utc).strftime("%B %d, %Y")
    reasons_block = "\n".join(f"{i}. {r}" for i, r in enumerate(payload.reasons[:4], 1))
    notice_text = (
        f"STATEMENT OF CREDIT DENIAL (Model Form C-1 - Regulation B, 12 C.F.R. Part 1002)\n"
        f"Date: {notice_date}\n"
        f"Applicant: {payload.applicant_name}\n"
        f"Address: {payload.applicant_address}\n\n"
        f"Principal Reasons:\n{reasons_block}\n\n"
        f"CRA: {payload.cra_name} | Disclosed Credit Score: {payload.fico_score}\n"
        f"Compliance Agency: Consumer Financial Protection Bureau, 1700 G Street NW, Washington, DC 20552"
    )
    latency_ms = (time.perf_counter() - t_start) * 1000.0
    req_id = telemetry.log_event(
        module="adverse_action",
        endpoint="/adverse-action",
        status="success",
        provider="template_reg_b",
        query_summary=f"FICO={payload.fico_score}, reasons={len(payload.reasons)}",
        total_ms=latency_ms,
    )
    return {
        "request_id": req_id,
        "notice_date": notice_date,
        "notice_text": notice_text,
        "latency_ms": round(latency_ms, 2),
    }


@app.get("/audit-logs")
def get_audit_logs(
    limit: int = Query(default=50, ge=1, le=500),
    status: Optional[str] = Query(default="all"),
    module: Optional[str] = Query(default="all"),
):
    rows = telemetry.fetch_recent_logs(limit=limit, status_filter=status, module_filter=module)
    return {"count": len(rows), "logs": rows}


@app.get("/metrics/summary")
def get_metrics():
    return telemetry.get_metrics_summary()
