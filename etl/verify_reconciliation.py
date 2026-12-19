"""Verify end-to-end reconciliation across Vintage (2007-2014) and Modern (2015-2018) Gold Parquet layers."""
import os
import duckdb

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    v_path = os.path.join(ROOT_DIR, "gold_historical_2007_2014", "vw_loans.parquet").replace("\\", "/")
    m_path = os.path.join(ROOT_DIR, "gold", "vw_loans.parquet").replace("\\", "/")

    con = duckdb.connect()
    v_cnt, v_funded = con.execute(f"SELECT count(*), round(sum(funded_amnt)/1e9, 2) FROM read_parquet('{v_path}')").fetchone()
    m_cnt, m_funded = con.execute(f"SELECT count(*), round(sum(funded_amnt)/1e9, 2) FROM read_parquet('{m_path}')").fetchone()

    print(f"Vintage (2007-2014): {v_cnt:>10,} loans | ${v_funded:.2f}B")
    print(f"Modern  (2015-2018): {m_cnt:>10,} loans | ${m_funded:.2f}B")
    print(f"Total Portfolio:     {v_cnt + m_cnt:>10,} loans | ${v_funded + m_funded:.2f}B")

    assert v_cnt + m_cnt == 2260668, f"Expected 2,260,668 reconciled loans, found {v_cnt + m_cnt}"
    print("Reconciliation check PASSED.")


if __name__ == "__main__":
    main()
