import os
import duckdb
import pandas as pd
import hashlib
import json
from typing import List

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_INPUT = os.path.join(PROJECT_ROOT, "data", "api_logs.jsonl")
DEFAULT_DB = os.path.join(PROJECT_ROOT, "data", "logs.duckdb")
DEFAULT_TABLE = "api_logs"


def standardize_df(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize incoming DataFrame to the expected schema.

    - Rename known alternate column names
    - Ensure timestamp, numeric and boolean types
    - Return DataFrame ready for ingestion
    """
    if df is None:
        return df

    # Common rename map (covers various source formats)
    rename_map = {
        "http_method": "method",
        "status_code": "status",
        "response_time_ms": "latency_ms",
        "response_time": "latency_ms",
        "latency": "latency_ms",
        "ingestion": "ingestion_time",
    }
    df = df.rename(columns=rename_map)

    # Lowercase column names for predictable matching
    df.columns = [c if c is None else c.strip() for c in df.columns]

    # Required fields
    required_fields = ["timestamp", "endpoint", "method", "status", "latency_ms"]
    missing = [f for f in required_fields if f not in df.columns]
    if missing:
        raise ValueError(f"Missing required fields after standardization: {missing}")

    # Convert timestamp
    try:
        df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    except Exception:
        df["timestamp"] = pd.to_datetime(df["timestamp"].astype(str), errors="coerce")

    # Numeric conversions
    df["latency_ms"] = pd.to_numeric(df["latency_ms"], errors="coerce")
    try:
        df["status"] = pd.to_numeric(df["status"], errors="coerce").astype("Int64")
    except Exception:
        df["status"] = pd.to_numeric(df["status"], errors="coerce")

    # Error flag if not present
    if "error_flag" not in df.columns:
        df["error_flag"] = df.get("status", 0) >= 400

    # Fill optional columns to avoid later key errors
    for col in ["request_id", "user_id", "session_id", "correlation_id", "ingestion_time"]:
        if col not in df.columns:
            df[col] = pd.NA

    # Replace infinities
    num_cols = df.select_dtypes(include=["number"]).columns
    df[num_cols] = df[num_cols].replace([pd.NA, float("inf"), float("-inf")], pd.NA)

    # Sort by timestamp if possible (handle different pandas versions)
    if "timestamp" in df.columns:
        ts = df["timestamp"]
        mono = getattr(ts, "is_monotonic_increasing", None)
        if mono is None:
            mono = getattr(ts, "is_monotonic", True)
        if not mono:
            df = df.sort_values("timestamp")

    return df


def read_source(path: str, fmt: str = None) -> pd.DataFrame:
    """Read a source file (auto-detect by extension if fmt is None)."""
    if fmt is None:
        ext = os.path.splitext(path)[1].lower()
        if ext in (".jsonl", ".ndjson", ".jl"):
            fmt = "jsonl"
        elif ext == ".json":
            fmt = "json"
        elif ext == ".csv":
            fmt = "csv"
        elif ext in (".parquet", ".pq"):
            fmt = "parquet"
        else:
            raise ValueError(f"Could not infer format from extension: {ext}")

    if fmt == "jsonl":
        df = pd.read_json(path, lines=True)
    elif fmt == "json":
        df = pd.read_json(path)
    elif fmt == "csv":
        # Use low_memory=False to reduce mixed-type inference issues
        df = pd.read_csv(path, low_memory=False)
    elif fmt == "parquet":
        df = pd.read_parquet(path)
    else:
        raise ValueError(f"Unsupported format: {fmt}")

    return df


def reconcile_sources(sources: List[str], out_dir: str = None) -> dict:
    """Compare multiple source files and produce a simple reconciliation report.

    Returns a dict with summary per source and writes `reconciliation_report.json` and `.csv` to out_dir if provided.
    """
    report = []
    for src in sources:
        try:
            df = read_source(src)
            df = standardize_df(df)
            row_count = len(df)
            dup_count = int(df.duplicated().sum())
            cols = list(df.columns)
            # simple sample hash based on request_ids if present
            sample_ids = "".join([str(x) for x in df.get("request_id", pd.Series([], dtype=object)).astype(str).head(100).tolist()])
            sample_hash = hashlib.md5(sample_ids.encode("utf-8")).hexdigest()
            report.append({
                "source": src,
                "rows": row_count,
                "duplicates": dup_count,
                "columns": ",".join(cols),
                "sample_hash": sample_hash
            })
        except Exception as e:
            report.append({"source": src, "error": str(e)})

    summary = {"sources": report}
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        jpath = os.path.join(out_dir, "reconciliation_report.json")
        cpath = os.path.join(out_dir, "reconciliation_report.csv")
        with open(jpath, "w", encoding="utf-8") as jf:
            json.dump(summary, jf, indent=2)
        # write CSV
        rows = []
        for r in report:
            rows.append(r)
        pd.DataFrame(rows).to_csv(cpath, index=False)
    return summary


def load_to_duckdb(input_path: str = DEFAULT_INPUT, db_path: str = DEFAULT_DB, table: str = DEFAULT_TABLE, fmt: str = None):
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"{input_path} not found. Run generate_logs.py or create sample data first.")

    os.makedirs(os.path.dirname(db_path), exist_ok=True)

    print(f"Reading {input_path}...")
    df = read_source(input_path, fmt)
    print(f"Read {len(df)} rows from source. Standardizing...")
    df = standardize_df(df)

    print(f"Ingesting into DuckDB at {db_path} (table: {table})...")
    conn = duckdb.connect(db_path)
    conn.register("df_view", df)

    # Check if table exists
    table_exists_query = f"""
        SELECT COUNT(*) 
        FROM information_schema.tables 
        WHERE table_name = '{table}'
    """
    table_exists = False
    try:
        table_exists = conn.execute(table_exists_query).fetchone()[0] > 0
    except Exception:
        table_exists = False

    if table_exists:
        db_cols = sorted([r[0] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()])
        df_cols = sorted(list(df.columns))
        if db_cols == df_cols:
            conn.execute(f"INSERT INTO {table} SELECT * FROM df_view")
            print(f"Appended {len(df)} rows to existing table '{table}'.")
        else:
            print("Schema mismatch detected. Replacing table.")
            print(f"  DB columns: {db_cols}")
            print(f"  DF columns: {df_cols}")
            conn.execute(f"DROP TABLE IF EXISTS {table}")
            conn.execute(f"CREATE TABLE {table} AS SELECT * FROM df_view")
            print(f"Replaced table '{table}' with {len(df)} rows.")
    else:
        conn.execute(f"CREATE TABLE {table} AS SELECT * FROM df_view")
        print(f"Created table '{table}' with {len(df)} rows.")

    row_count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    print(f"Verification: Table '{table}' now contains {row_count} rows.")

    sample = conn.execute(f"SELECT * FROM {table} LIMIT 1").fetchdf()
    print(f"Columns in table: {list(sample.columns)}")

    conn.close()
    print("Done. DuckDB table ingested successfully.")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Load logs into DuckDB from multiple source formats and optionally reconcile sources.")
    parser.add_argument("--input", "-i", help="Input file path (csv/json/jsonl/parquet)", default=DEFAULT_INPUT)
    parser.add_argument("--format", "-f", help="Input format override (csv|json|jsonl|parquet)", default=None)
    parser.add_argument("--db", "-d", help="DuckDB file path", default=DEFAULT_DB)
    parser.add_argument("--table", "-t", help="Destination table name", default=DEFAULT_TABLE)
    parser.add_argument("--reconcile-sources", "-r", help="Comma-separated list of source files to reconcile (writes reconciliation_report.* to data/)", default=None)
    args = parser.parse_args()

    if args.reconcile_sources:
        sources = [s.strip() for s in args.reconcile_sources.split(",") if s.strip()]
        out = os.path.join(os.path.dirname(args.db), "reconciliation_report")
        print("Reconciling sources:", sources)
        res = reconcile_sources(sources, out_dir=os.path.dirname(args.db))
        print(json.dumps(res, indent=2))
    else:
        load_to_duckdb(input_path=args.input, db_path=args.db, table=args.table, fmt=args.format)