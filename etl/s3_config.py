"""Shared DuckDB + MinIO/S3 connection configuration using environment variables."""
import os
import duckdb


def get_s3_duckdb_connection() -> duckdb.DuckDBPyConnection:
    """Create a DuckDB connection configured for local or remote S3/MinIO object storage."""
    endpoint = os.getenv("MINIO_ENDPOINT", "127.0.0.1:9000")
    access_key = os.getenv("MINIO_ACCESS_KEY", "")
    secret_key = os.getenv("MINIO_SECRET_KEY", "")
    use_ssl = os.getenv("MINIO_USE_SSL", "false").lower() == "true"

    if not access_key or not secret_key:
        raise EnvironmentError(
            "Missing MinIO credentials. Set MINIO_ACCESS_KEY and MINIO_SECRET_KEY environment variables (see .env.example)."
        )

    con = duckdb.connect()
    con.execute(
        f"""
        INSTALL httpfs;
        LOAD httpfs;
        SET s3_endpoint = '{endpoint}';
        SET s3_access_key_id = '{access_key}';
        SET s3_secret_access_key = '{secret_key}';
        SET s3_use_ssl = {'true' if use_ssl else 'false'};
        SET s3_url_style = 'path';
        """
    )
    return con
