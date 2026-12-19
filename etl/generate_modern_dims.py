"""Generate Modern Era (2015-2018) Gold dimension Parquet tables from gold/vw_loans.parquet."""
import os
import duckdb

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOLD_DIR = os.path.join(ROOT_DIR, "gold").replace("\\", "/")


def main():
    con = duckdb.connect()
    print("Generating dimensions from gold/vw_loans.parquet...")

    con.execute(
        f"""
        COPY (
            SELECT DISTINCT
                issue_d,
                CAST(strftime(issue_d, '%Y%m%d') AS INTEGER) AS date_key,
                year(issue_d) AS loan_year,
                month(issue_d) AS loan_month,
                strftime(issue_d, '%b') AS month_name,
                'Q' || quarter(issue_d) AS loan_quarter
            FROM read_parquet('{GOLD_DIR}/vw_loans.parquet')
            WHERE issue_d IS NOT NULL
            ORDER BY issue_d
        ) TO '{GOLD_DIR}/dim_date.parquet' (FORMAT PARQUET);
        """
    )

    con.execute(
        f"""
        COPY (
            SELECT DISTINCT
                grade,
                CASE grade
                    WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3
                    WHEN 'D' THEN 4 WHEN 'E' THEN 5 WHEN 'F' THEN 6
                    WHEN 'G' THEN 7 ELSE 8
                END AS grade_rank
            FROM read_parquet('{GOLD_DIR}/vw_loans.parquet')
            WHERE grade IS NOT NULL AND grade != ''
            ORDER BY grade_rank
        ) TO '{GOLD_DIR}/dim_grade.parquet' (FORMAT PARQUET);
        """
    )

    con.execute(
        f"""
        COPY (
            SELECT DISTINCT
                purpose,
                CASE purpose
                    WHEN 'debt_consolidation' THEN 'Debt Consolidation'
                    WHEN 'credit_card' THEN 'Credit Card'
                    WHEN 'home_improvement' THEN 'Home Improvement'
                    WHEN 'other' THEN 'Other'
                    WHEN 'major_purchase' THEN 'Major Purchase'
                    WHEN 'small_business' THEN 'Small Business'
                    WHEN 'car' THEN 'Car'
                    WHEN 'medical' THEN 'Medical'
                    WHEN 'moving' THEN 'Moving'
                    WHEN 'vacation' THEN 'Vacation'
                    WHEN 'house' THEN 'House'
                    WHEN 'wedding' THEN 'Wedding'
                    WHEN 'renewable_energy' THEN 'Renewable Energy'
                    WHEN 'educational' THEN 'Educational'
                    ELSE purpose
                END AS purpose_name
            FROM read_parquet('{GOLD_DIR}/vw_loans.parquet')
            WHERE purpose IS NOT NULL AND purpose != ''
            ORDER BY purpose
        ) TO '{GOLD_DIR}/dim_purpose.parquet' (FORMAT PARQUET);
        """
    )

    con.execute(
        f"""
        COPY (
            SELECT DISTINCT
                addr_state,
                CASE
                    WHEN addr_state IN ('AZ','CO','ID','MT','NV','NM','UT','WY','AK','CA','HI','OR','WA') THEN 'West'
                    WHEN addr_state IN ('IL','IN','MI','OH','WI','IA','KS','MN','MO','NE','ND','SD') THEN 'Midwest'
                    WHEN addr_state IN ('DE','FL','GA','MD','NC','SC','VA','DC','WV','AL','KY','MS','TN','AR','LA','OK','TX') THEN 'South'
                    WHEN addr_state IN ('CT','ME','MA','NH','RI','VT','NJ','NY','PA') THEN 'Northeast'
                    ELSE 'Other'
                END AS Region
            FROM read_parquet('{GOLD_DIR}/vw_loans.parquet')
            WHERE addr_state IS NOT NULL AND addr_state != ''
            ORDER BY addr_state
        ) TO '{GOLD_DIR}/dim_geography.parquet' (FORMAT PARQUET);
        """
    )

    for f in ["dim_date.parquet", "dim_grade.parquet", "dim_purpose.parquet", "dim_geography.parquet"]:
        c = con.execute(f"SELECT count(*) FROM read_parquet('{GOLD_DIR}/{f}')").fetchone()[0]
        print(f"  gold/{f}: {c} rows")
    con.close()


if __name__ == "__main__":
    main()
