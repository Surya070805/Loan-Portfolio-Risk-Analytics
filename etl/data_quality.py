"""DataOps schema, range, null & duplicate validation gate with quarantine routing.

Validates incoming loan records before they enter Gold Parquet or ML training tables.
Bad rows are routed to a quarantine list/JSON instead of silently poisoning downstream BI/ML.

Usage:
    python etl/data_quality.py --self-test
"""
from __future__ import annotations

import json
import sys
from typing import Any, Dict, List, Set, Tuple

REQUIRED_FIELDS = ("id", "loan_amnt", "annual_inc", "dti", "fico_score")


def validate_loan_batch(rows: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Partition raw loan records into (valid_rows, quarantined_rows)."""
    valid: List[Dict[str, Any]] = []
    quarantined: List[Dict[str, Any]] = []
    seen_ids: Set[str] = set()

    for idx, row in enumerate(rows):
        errors: List[str] = []

        for field in REQUIRED_FIELDS:
            if row.get(field) is None or row.get(field) == "":
                errors.append(f"missing:{field}")

        loan_id = str(row.get("id", "")).strip()
        if loan_id:
            if loan_id in seen_ids:
                errors.append("duplicate:id")
            else:
                seen_ids.add(loan_id)

        try:
            if row.get("loan_amnt") is not None and float(row["loan_amnt"]) <= 0:
                errors.append("range:loan_amnt<=0")
        except (TypeError, ValueError):
            errors.append("type:loan_amnt")

        try:
            if row.get("annual_inc") is not None and float(row["annual_inc"]) <= 0:
                errors.append("range:annual_inc<=0")
        except (TypeError, ValueError):
            errors.append("type:annual_inc")

        try:
            if row.get("dti") is not None:
                dti = float(row["dti"])
                if not (0 <= dti <= 100):
                    errors.append("range:dti_out_of_bounds")
        except (TypeError, ValueError):
            errors.append("type:dti")

        try:
            if row.get("fico_score") is not None:
                fico = float(row["fico_score"])
                if not (300 <= fico <= 850):
                    errors.append("range:fico_out_of_bounds")
        except (TypeError, ValueError):
            errors.append("type:fico_score")

        if errors:
            quarantined.append({"row_index": idx, "record": row, "errors": errors})
        else:
            valid.append(row)

    return valid, quarantined


def _self_test() -> None:
    sample = [
        {"id": "L-1", "loan_amnt": 15000, "annual_inc": 85000, "dti": 14.5, "fico_score": 730},
        {"id": "L-2", "loan_amnt": 25000, "annual_inc": 120000, "dti": 18.0, "fico_score": 690},
        {"id": "L-1", "loan_amnt": 15000, "annual_inc": 85000, "dti": 14.5, "fico_score": 730},  # duplicate
        {"id": "L-3", "loan_amnt": -500, "annual_inc": 60000, "dti": 140.0, "fico_score": 950},  # range errors
        {"id": "L-4", "loan_amnt": 10000, "annual_inc": None, "dti": 12.0, "fico_score": 700},  # null required
    ]
    valid, bad = validate_loan_batch(sample)
    assert len(valid) == 2, f"Expected 2 valid rows, got {len(valid)}"
    assert len(bad) == 3, f"Expected 3 quarantined rows, got {len(bad)}"
    assert "duplicate:id" in bad[0]["errors"]
    assert "range:loan_amnt<=0" in bad[1]["errors"]
    assert "range:dti_out_of_bounds" in bad[1]["errors"]
    assert "range:fico_out_of_bounds" in bad[1]["errors"]
    assert "missing:annual_inc" in bad[2]["errors"]
    print(json.dumps({"self_test": "passed", "valid_count": len(valid), "quarantined_count": len(bad)}))


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        _self_test()
    else:
        print("Pass --self-test to verify data quality rules.")
