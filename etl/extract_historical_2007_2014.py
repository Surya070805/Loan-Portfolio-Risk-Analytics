"""Extract 2007-2014 Historical Vintage LendingClub loans (466,345 rows) into Gold Parquet Star Schema."""
import os
from s3_config import get_s3_duckdb_connection

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT_DIR, "gold_historical_2007_2014")


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    con = get_s3_duckdb_connection()
    out_posix = OUT_DIR.replace("\\", "/")

    print("Extracting 2007-2014 vintage vw_loans.parquet...")
    con.execute(
        f"""
        COPY (
            SELECT
                TRY_CAST(id AS BIGINT) AS loan_id,
                CAST(loan_amnt AS DOUBLE) AS loan_amnt,
                CAST(funded_amnt AS DOUBLE) AS funded_amnt,
                CAST(funded_amnt_inv AS DOUBLE) AS funded_amnt_inv,
                COALESCE(term, ' 36 months') AS term,
                CAST(int_rate AS DOUBLE) AS int_rate,
                CAST(installment AS DOUBLE) AS installment,
                grade,
                sub_grade,
                COALESCE(emp_title, 'Not Reported') AS emp_title,
                COALESCE(emp_length, 'Unknown') AS emp_length,
                COALESCE(home_ownership, 'OTHER') AS home_ownership,
                CAST(annual_inc AS DOUBLE) AS annual_inc,
                COALESCE(verification_status, 'Not Verified') AS verification_status,
                CAST(strptime(issue_d, '%b-%Y') AS TIMESTAMP) AS issue_d,
                CAST(RIGHT(issue_d, 4) AS BIGINT) AS issue_year,
                loan_status,
                CASE
                    WHEN loan_status IN ('Fully Paid', 'Current', 'Does not meet the credit policy. Status:Fully Paid') THEN 'Good'
                    ELSE 'Bad'
                END AS loan_outcome,
                CASE
                    WHEN loan_status IN ('Fully Paid', 'Current', 'Does not meet the credit policy. Status:Fully Paid') THEN 0
                    ELSE 1
                END AS is_default,
                1 AS is_matured,
                purpose,
                COALESCE(title, purpose) AS title,
                COALESCE(zip_code, '000xx') AS zip_code,
                addr_state,
                CAST(dti AS DOUBLE) AS dti,
                CAST(delinq_2yrs AS BIGINT) AS delinq_2yrs,
                CAST(fico_range_low AS BIGINT) AS fico_range_low,
                CAST(fico_range_high AS BIGINT) AS fico_range_high,
                (CAST(fico_range_low AS DOUBLE) + CAST(fico_range_high AS DOUBLE)) / 2.0 AS fico_score,
                CAST(open_acc AS BIGINT) AS open_acc,
                CAST(pub_rec AS BIGINT) AS pub_rec,
                CAST(revol_bal AS DOUBLE) AS revol_bal,
                CAST(total_acc AS BIGINT) AS total_acc,
                COALESCE(TRY_CAST(bc_open_to_buy AS DOUBLE), 0.0) AS bc_open_to_buy,
                COALESCE(TRY_CAST(bc_util AS DOUBLE), 0.0) AS bc_util
            FROM read_csv_auto('s3://lending-club/accepted_2007_to_2018Q4.csv', ignore_errors=true)
            WHERE issue_d IS NOT NULL
              AND RIGHT(issue_d, 4) BETWEEN '2007' AND '2014'
              AND TRY_CAST(id AS BIGINT) IS NOT NULL
        ) TO '{out_posix}/vw_loans.parquet' (FORMAT PARQUET, COMPRESSION ZSTD);
        """
    )

    con.execute(
        f"""
        COPY (
            SELECT
                issue_d,
                CAST(strftime(issue_d, '%Y%m%d') AS BIGINT) AS date_key,
                CAST(YEAR(issue_d) AS BIGINT) AS loan_year,
                CAST(MONTH(issue_d) AS BIGINT) AS loan_month,
                strftime(issue_d, '%B') AS month_name,
                CAST(QUARTER(issue_d) AS BIGINT) AS loan_quarter
            FROM (SELECT DISTINCT issue_d FROM read_parquet('{out_posix}/vw_loans.parquet'))
            ORDER BY issue_d
        ) TO '{out_posix}/dim_date.parquet' (FORMAT PARQUET, COMPRESSION ZSTD);
        """
    )

    con.execute(
        f"""
        COPY (
            SELECT DISTINCT
                grade,
                CASE grade WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3 WHEN 'D' THEN 4 WHEN 'E' THEN 5 WHEN 'F' THEN 6 ELSE 7 END AS grade_rank
            FROM read_parquet('{out_posix}/vw_loans.parquet')
            WHERE grade IS NOT NULL
            ORDER BY grade_rank
        ) TO '{out_posix}/dim_grade.parquet' (FORMAT PARQUET, COMPRESSION ZSTD);
        """
    )

    con.execute(
        f"""
        COPY (
            SELECT DISTINCT purpose, INITCAP(REPLACE(purpose, '_', ' ')) AS purpose_name
            FROM read_parquet('{out_posix}/vw_loans.parquet')
            WHERE purpose IS NOT NULL
            ORDER BY purpose
        ) TO '{out_posix}/dim_purpose.parquet' (FORMAT PARQUET, COMPRESSION ZSTD);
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
                    WHEN addr_state IN ('CT','ME','MA','NH','RI','VT','NJ','NY','PA') THEN 'Northeast'
                    ELSE 'South'
                END AS Region
            FROM read_parquet('{out_posix}/vw_loans.parquet')
            WHERE addr_state IS NOT NULL
            ORDER BY addr_state
        ) TO '{out_posix}/dim_geography.parquet' (FORMAT PARQUET, COMPRESSION ZSTD);
        """
    )
    con.close()
    print("2007-2014 Vintage Gold layer built successfully.")


if __name__ == "__main__":
    main()
