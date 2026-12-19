import os
import sys
import json
import urllib.request
import re

# Ensure UTF-8 console output on Windows
sys.stdout.reconfigure(encoding='utf-8')

# Master Metadata Catalog
DOCUMENTS_METADATA = [
    {
        "document_id": "LC_SEC_2009_PROSPECTUS",
        "document_title": "LendingClub 2009 SEC Prospectus (Form 424B3)",
        "source": "U.S. Securities and Exchange Commission (SEC EDGAR)",
        "document_type": "Prospectus / Regulatory Registration",
        "policy_category": "01_credit_eligibility, 02_credit_grading, 03_pricing_policy",
        "effective_date": "2009-07-02",
        "publication_date": "2009-07-02",
        "applicable_period": "Historical P2P Era (2007-2012)",
        "authority": "Primary Regulatory Filing",
        "product": "Unsecured Personal Loans",
        "confidentiality": "Public SEC Disclosure",
        "version": "1.0",
        "source_url": "https://www.sec.gov/Archives/edgar/data/1409970/000095012309027114/f53045b3e424b3.htm",
        "filename": "lendingclub_2009_sec_prospectus.html",
        "summary": "Foundational underwriting prospectus. Documents initial borrower eligibility rules (minimum 660 FICO score, maximum 25% DTI), A1-G5 loan grading formula, interest rate determination, and early recovery servicing policies."
    },
    {
        "document_id": "LC_SEC_2017_10K",
        "document_title": "LendingClub 2017 Annual Report (Form 10-K)",
        "source": "U.S. Securities and Exchange Commission (SEC EDGAR)",
        "document_type": "Annual Report (10-K)",
        "policy_category": "05_risk_management, 08_historical_evolution",
        "effective_date": "2017-12-31",
        "publication_date": "2018-02-27",
        "applicable_period": "Credit Tightening Era (2016-2017)",
        "authority": "Primary Financial Disclosure",
        "product": "Consumer Lending Portfolio",
        "confidentiality": "Public SEC Disclosure",
        "version": "1.0",
        "source_url": "https://www.sec.gov/Archives/edgar/data/1409970/000140997018000231/a201710-k.htm",
        "filename": "lendingclub_2017_10k_annual_report.html",
        "summary": "Crucial risk management filing documenting the underperformance and elevated delinquency in higher-risk loan grades (E, F, G) and detailed credit policy interventions enacted in 2016 and 2017."
    },
    {
        "document_id": "LC_SEC_2019_CREDIT_POLICY",
        "document_title": "Credit and Collection Policy Exhibit 10.1",
        "source": "U.S. Securities and Exchange Commission (SEC EDGAR)",
        "document_type": "Material Definitive Agreement Exhibit",
        "policy_category": "04_collections_and_servicing, 01_credit_eligibility",
        "effective_date": "2019-03-31",
        "publication_date": "2019-06-06",
        "applicable_period": "Modern Institutional Era (2018-2020)",
        "authority": "Primary Legal Agreement",
        "product": "Seller/Servicer Personal Loans",
        "confidentiality": "Public (Select Proprietary Thresholds Redacted)",
        "version": "2.0",
        "source_url": "https://www.sec.gov/Archives/edgar/data/1409970/000140997019000692/exhibit101asfiledon6619war.htm",
        "filename": "lendingclub_2019_credit_collection_policy.html",
        "summary": "Formal legal framework governing Seller/Servicer Credit and Collection standards, borrower identification, verification requirements, servicing triggers, and charge-off timelines."
    },
    {
        "document_id": "LC_SEC_2025_10K",
        "document_title": "LendingClub 2024-2025 Annual Report (Form 10-K)",
        "source": "U.S. Securities and Exchange Commission (SEC EDGAR)",
        "document_type": "Annual Report (10-K)",
        "policy_category": "05_risk_management, 07_investor_funding, 08_historical_evolution",
        "effective_date": "2024-12-31",
        "publication_date": "2025-02-14",
        "applicable_period": "Digital Marketplace Bank Era (Post-Radius Bank Acquisition)",
        "authority": "Primary Financial Disclosure",
        "product": "Full Banking & Lending Operations",
        "confidentiality": "Public SEC Disclosure",
        "version": "3.0",
        "source_url": "https://www.sec.gov/Archives/edgar/data/1409970/000140997025000009/lc-20241231.htm",
        "filename": "lendingclub_2025_10k_annual_report.html",
        "summary": "Modern digital bank operating disclosure, outlining retained balance sheet loans vs. marketplace-sold loan pools, current underwriting technology, and deposit-funded liquidity."
    },
    {
        "document_id": "REG_CFPB_ECOA_REGB",
        "document_title": "CFPB Regulation B (Equal Credit Opportunity Act) - 12 CFR Part 1002",
        "source": "Consumer Financial Protection Bureau (CFPB)",
        "document_type": "Federal Banking Regulation",
        "policy_category": "06_regulatory_compliance",
        "effective_date": "2013-01-18",
        "publication_date": "2024-01-01",
        "applicable_period": "Universal Regulatory Framework",
        "authority": "Federal Statutory Authority",
        "product": "All Consumer Credit",
        "confidentiality": "Public Federal Regulation",
        "version": "12 CFR Part 1002",
        "source_url": "https://www.consumerfinance.gov/rules-policy/regulations/1002/",
        "filename": "cfpb_regulation_b_ecoa.html",
        "summary": "Mandatory compliance rules on credit discrimination, prohibited evaluation criteria, permissible credit scoring system standards, and Adverse Action Notice disclosure requirements."
    }
]

def save_manifest(base_dir):
    manifest_path = os.path.join(base_dir, "metadata_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(DOCUMENTS_METADATA, f, indent=2)
    print(f"✅ Metadata catalog successfully written to: {manifest_path}")

def download_documents(base_dir):
    raw_dir = os.path.join(base_dir, "raw_documents")
    os.makedirs(raw_dir, exist_ok=True)
    
    # SEC EDGAR requires a custom User-Agent in the format: Sample Company Name AdminContact@<sample company domain>.com
    headers = {
        "User-Agent": "AcademicFinanceResearch/1.0 (suryanarayanan.portfolio@study.edu)"
    }
    
    for doc in DOCUMENTS_METADATA:
        target_file = os.path.join(raw_dir, doc["filename"])
        print(f"📥 Fetching: {doc['document_title']}...")
        if os.path.exists(target_file) and os.path.getsize(target_file) > 10000:
            print(f"   ⏩ Already downloaded: {doc['filename']} ({os.path.getsize(target_file):,} bytes)")
            continue
            
        try:
            req = urllib.request.Request(doc["source_url"], headers=headers)
            with urllib.request.urlopen(req, timeout=30) as response, open(target_file, "wb") as out_file:
                out_file.write(response.read())
            print(f"   ✅ Saved: {doc['filename']} ({os.path.getsize(target_file):,} bytes)")
        except Exception as e:
            print(f"   ⚠️ Could not directly fetch {doc['document_id']}: {e}")

if __name__ == "__main__":
    base_dir = r"c:\Users\23f20\Downloads\Finance Dashboard\lendingclub_credit_rag"
    save_manifest(base_dir)
    download_documents(base_dir)
