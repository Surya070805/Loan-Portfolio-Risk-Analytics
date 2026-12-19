"""Extract all 2015-2018 Modern Institutional LendingClub loans (1,794,323 rows) into Gold Parquet."""
import os
import time
from s3_config import get_s3_duckdb_connection

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT_DIR, "gold")


def main():
    start_t = time.time()
    os.makedirs(OUT_DIR, exist_ok=True)
    out_posix = OUT_DIR.replace("\\", "/")
    con = get_s3_duckdb_connection()

    print("Extracting full 2015-2018 loans (1.79M) from MinIO S3...")
    con.execute(
        f"""
        COPY (
            SELECT
                COALESCE(try_cast(id AS BIGINT), row_number() OVER()) AS loan_id,
                try_cast(loan_amnt AS DOUBLE) AS loan_amnt,
                try_cast(funded_amnt AS DOUBLE) AS funded_amnt,
                try_cast(funded_amnt_inv AS DOUBLE) AS funded_amnt_inv,
                term,
                try_cast(replace(int_rate, '%', '') AS DOUBLE) AS int_rate,
                try_cast(installment AS DOUBLE) AS installment,
                trim(grade) AS grade,
                trim(sub_grade) AS sub_grade,
                emp_title,
                emp_length,
                home_ownership,
                try_cast(annual_inc AS DOUBLE) AS annual_inc,
                verification_status,
                strptime(issue_d, '%b-%Y')::DATE AS issue_d,
                try_cast(right(issue_d, 4) AS INTEGER) AS issue_year,
                loan_status,
                CASE WHEN loan_status IN ('Fully Paid', 'Current') THEN 'Good' ELSE 'Bad' END AS loan_outcome,
                CASE WHEN loan_status IN ('Charged Off', 'Default', 'Late (31-120 days)') THEN 1 ELSE 0 END AS is_default,
                CASE WHEN loan_status IN ('Fully Paid', 'Charged Off', 'Default') THEN 1 ELSE 0 END AS is_matured,
                purpose,
                title,
                zip_code,
                addr_state,
                try_cast(dti AS DOUBLE) AS dti,
                try_cast(delinq_2yrs AS DOUBLE) AS delinq_2yrs,
                try_cast(fico_range_low AS DOUBLE) AS fico_range_low,
                try_cast(fico_range_high AS DOUBLE) AS fico_range_high,
                (try_cast(fico_range_low AS DOUBLE) + try_cast(fico_range_high AS DOUBLE)) / 2.0 AS fico_score,
                try_cast(open_acc AS DOUBLE) AS open_acc,
                try_cast(pub_rec AS DOUBLE) AS pub_rec,
                try_cast(revol_bal AS DOUBLE) AS revol_bal,
                try_cast(revol_util AS DOUBLE) AS revol_util,
                try_cast(total_pymnt AS DOUBLE) AS total_pymnt,
                try_cast(recoveries AS DOUBLE) AS recoveries,
                try_cast(total_acc AS DOUBLE) AS total_acc,
                COALESCE(try_cast(bc_open_to_buy AS DOUBLE), 0.0) AS bc_open_to_buy,
                COALESCE(try_cast(bc_util AS DOUBLE), 0.0) AS bc_util
            FROM read_csv_auto('s3://lending-club/accepted_2007_to_2018Q4.csv', all_varchar=True)
            WHERE issue_d IS NOT NULL
              AND issue_d != ''
              AND right(issue_d, 4) IN ('2015', '2016', '2017', '2018')
        ) TO '{out_posix}/vw_loans.parquet' (FORMAT PARQUET, COMPRESSION ZSTD);
        """
    )

    cnt, funded, int_rate = con.execute(
        f"SELECT count(*), round(sum(funded_amnt)/1e9, 2), round(avg(int_rate), 2) FROM read_parquet('{out_posix}/vw_loans.parquet')"
    ).fetchone()
    con.close()
    print(f"Completed in {time.time() - start_t:.2f}s -> {cnt:,} loans | ${funded}B | Avg Rate: {int_rate}%")


if __name__ == "__main__":
    main()
