# LendingClub Enterprise Credit Intelligence & Risk Analytics Platform

An end-to-end **Data Engineering, Business Intelligence, Credit Risk ML, and Hybrid Regulatory RAG** platform built on the complete **2,260,668-loan (\$34.00 Billion)** SEC LendingClub dataset (2007–2018).

---

## Architecture Overview

```mermaid
flowchart TD
    subgraph Bronze["1. Bronze Layer (MinIO S3 Object Storage)"]
        RAW["accepted_2007_to_2018Q4.csv<br/>2,260,668 SEC Loans ($34.00B)"]
    end

    subgraph SilverGold["2. Silver/Gold Layer (DuckDB Columnar ETL -> ZSTD Parquet)"]
        VINT["gold_historical_2007_2014/<br/>466,345 Loans ($6.66B, 100% Matured)"]
        MOD["gold/<br/>1,794,323 Loans ($27.34B, Modern Era)"]
    end

    subgraph BI["3. Enterprise BI & Microsoft Fabric"]
        PBIP_V["Finance Dash Board (2007-2014 Vintage).pbip"]
        PBIP_LH["Finance Dash Board (Lakehouse).pbip -> lh_lending_club"]
        PBIP_SQL["Finance Dash Board (SQL Server Express).pbix"]
    end

    subgraph App["4. Deployable AI Platform (app.py — Streamlit + Docker)"]
        ML["Calibrated XGBoost + Scorecard Engine<br/>(Zero Post-Origination Leakage)"]
        RAG["Hybrid Regulatory RAG<br/>(ChromaDB 2,100 Vectors + BM25 RRF)"]
        ECOA["CFPB Reg B Model Form C-1<br/>Adverse Action Notice Generator"]
    end

    RAW --> VINT & MOD
    VINT --> PBIP_V
    MOD --> PBIP_LH
    RAW --> ML
    App --> RAG --> ECOA
```

---

## Core Engineering Pillars

### 1. Full Portfolio Data Engineering (`etl/`)
- **Complete SEC Reconciliation**: Eliminates silent filtering bias by reconciling **100% of all 2,260,668 originated loans** across two distinct lifecycle eras:
  - **2007–2014 Foundation & GFC Vintage**: **466,345 loans** (\$6.66B funded, 13.83% avg rate, 100% matured outcomes).
  - **2015–2018 Modern Institutional Era**: **1,794,323 loans** (\$27.34B funded, 12.90% avg rate, `is_matured` seasoning flag).
- **Zero-Cloud-Compute Local Lakehouse**: Streams raw multi-GB CSVs directly from MinIO S3 via DuckDB HTTPFS into compressed Star Schema Parquet (`vw_loans`, `dim_date`, `dim_grade`, `dim_purpose`, `dim_geography`).

### 2. Enterprise BI & Fabric Semantic Models (`.pbip` / PBIR / TMDL)
- **Three Parallel BI Pipelines** in Power BI Developer Mode (`TMDL` + `PBIR`):
  - [Finance Dash Board (2007-2014 Vintage).pbip](Finance%20Dash%20Board%20(2007-2014%20Vintage).pbip) — Historical GFC/IPO vintage analytics.
  - [Finance Dash Board (Lakehouse).pbip](Finance%20Dash%20Board%20(Lakehouse).pbip) — Connected to Microsoft Fabric `lh_lending_club` SQL analytics endpoint alongside `sm_loan_portfolio_directlake` for Gateway vs. Cloud refresh benchmarking.
  - [Finance Dash Board.pbip](Finance%20Dash%20Board.pbip) — Local ZSTD Gold Parquet analytics model.
- Includes **22 DAX measures**, calibrated risk tiering, and sorted Star Schema dimensions (`Grade A–G`, `Region`, `Purpose Name`).

### 3. Leakage-Free Credit Risk Modeling (`notebooks/`, `lendingclub_credit_rag/train_underwriting_model.py`)
- Predicts **Probability of Default (PD)** strictly using **application-time features** (`fico_score`, `dti`, `annual_inc`, `revol_bal`, `revol_util`, `loan_amnt`, `term`, `emp_length`, `home_ownership`, `purpose`, `verification_status`) with zero post-origination leakage (`recoveries`, `total_pymnt`).
- Outputs Basel-aligned Credit Grades (`A`–`G`), automated approval/review/decline routing, and top quantitative risk drivers.

### 4. Hybrid Regulatory RAG & CFPB Reg B Compliance (`lendingclub_credit_rag/`, `app.py`)
- **Primary Filing Corpus (2,100 Chunks)**: Indexed from 5 real regulatory sources:
  1. LendingClub 2009 SEC Prospectus (Form 424B3)
  2. LendingClub 2017 Annual Report (Form 10-K)
  3. LendingClub 2019 Credit & Collection Policy (Exhibit 10.1)
  4. LendingClub 2024–2025 Annual Report (Form 10-K, post-Radius Bank acquisition)
  5. CFPB Regulation B / Equal Credit Opportunity Act (12 C.F.R. Part 1002)
- **Hybrid Retrieval + RRF**: Fuses **ChromaDB** dense cosine similarity (`all-MiniLM-L6-v2`, 384-d) with **BM25** lexical scoring via Reciprocal Rank Fusion (`Recall@4 = 100%`, `MRR@4 = 0.850`), metadata-filtered across all 5 policy eras.
- **Pydantic Data Contracts & Lakehouse Verification**: Every response conforms to `CreditPolicyAnalysis` (`schemas.py`) and cross-checks policy claims against live/pre-aggregated 2.26M loan portfolio metrics (`portfolio_stats.json`).
- **ECOA Adverse Action Generator**: Automatically maps high-risk model rejections into downloadable CFPB **Model Form C-1** notices.

---

## Repository Structure

```text
├── .github/workflows/ci.yml              # Automated CI validation (ML inference + Hybrid RAG)
├── .streamlit/config.toml                # Production Streamlit theme & server config
├── .env.example                          # Template for optional GEMINI / OPENAI / MINIO vars
├── Dockerfile                            # Containerized deployment image
├── requirements.txt                      # Portable Python dependencies
├── app.py                                # Streamlit Credit Intelligence Hub
├── run_app.bat                           # Windows 1-click app launcher
│
├── etl/                                  # DuckDB + MinIO S3 Gold Star Schema ETL
│   ├── s3_config.py
│   ├── extract_historical_2007_2014.py
│   ├── extract_modern_full.py
│   ├── generate_modern_dims.py
│   └── verify_reconciliation.py
│
├── notebooks/                            # ML Credit Default Modeling & Reject Inference
│   └── lending-club-loan-defaulters-prediction.ipynb
│
├── lendingclub_credit_rag/               # Hybrid RAG, ChromaDB, Pydantic & ML Artifacts
│   ├── download_corpus.py
│   ├── chunk_and_enrich.py
│   ├── generate_embeddings.py
│   ├── build_chroma_db.py
│   ├── schemas.py
│   ├── llm_pipeline.py
│   ├── train_underwriting_model.py
│   ├── evaluate_rag.py
│   ├── portfolio_stats.json
│   ├── chroma_db/
│   └── model_artifacts/
│
├── sql/                                  # Legacy SQL Server star-schema queries & docs
├── scripts/                              # Local MinIO & DuckDB launcher utilities
├── tests/                                # Automated verification suite
│   └── test_platform.py
│
├── Finance Dash Board.pbip               # Local Gold Parquet PBIP project
├── Finance Dash Board (Lakehouse).pbip   # Microsoft Fabric Lakehouse PBIP project
└── Finance Dash Board (2007-2014 Vintage).pbip  # 2007-2014 Vintage PBIP project
```

---

## Quick Start & Deployment

### Option 1: Run Locally
```bash
pip install -r requirements.txt
streamlit run app.py --server.port 8501
```
*(Or double-click `run_app.bat` on Windows. Offline RAG synthesis and ML underwriting work immediately with zero API keys; optionally add a Gemini or OpenAI key in the sidebar.)*

### Option 2: Run via Docker
```bash
docker build -t lendingclub-credit-intelligence .
docker run -p 8501:8501 lendingclub-credit-intelligence
```

### Option 3: Deploy to Streamlit Community Cloud
1. Push this repository to GitHub (`.gitignore` automatically excludes large raw CSVs, local `.pbi` caches, and `.env` secrets while preserving `lendingclub_credit_rag/chroma_db/`, `model_artifacts/`, and `portfolio_stats.json`).
2. Create a new app in [Streamlit Community Cloud](https://share.streamlit.io/) pointing to `app.py`.
3. Optionally add `GEMINI_API_KEY` or `OPENAI_API_KEY` in **App Secrets** (or let users supply keys in the UI or use Offline Synthesis).

### Run Automated Verification Tests
```bash
python tests/test_platform.py
```
