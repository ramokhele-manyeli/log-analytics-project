# Integration Guide — Ingesting API logs into DuckDB

This guide describes how to prepare and ingest API log files into the project's DuckDB instance and how to run source reconciliation checks.

## Prerequisites

- Python 3.8+ and project dependencies installed (`requirements.txt`).
- Optional: `pyarrow` or `fastparquet` to read/write Parquet files.

## Key files

- `scripts/load_to_duckdb.py` — ingestion and standardization utility.
- `scripts/create_sample_data.py` — generates sample datasets under `data/` for local testing.

## Generate sample data

Run the sample generator to produce small test files in `data/`:

```bash
python scripts/create_sample_data.py
```

Generated files (examples): `sample_api_logs.jsonl`, `sample_api_logs.json`, `sample_api_logs.csv`, and (if supported) `sample_api_logs.parquet`.

## Load a source file into DuckDB

Auto-detect format by extension:

```bash
python scripts/load_to_duckdb.py --input data/sample_api_logs.jsonl --db data/logs.duckdb --table api_logs
```

Force a specific format with `--format` (options: `csv`, `json`, `jsonl`, `parquet`):

```bash
python scripts/load_to_duckdb.py -i data/sample_api_logs.csv -f csv -d data/logs.duckdb -t api_logs
```

Behavior notes

- Column normalization: `standardize_df()` maps common alternate names (e.g., `http_method` → `method`, `status_code` → `status`, `response_time_ms` → `latency_ms`) and coerces types for `timestamp`, `status`, and `latency_ms`.
- Schema handling: if the destination table exists and schemas match, rows are appended; if schemas differ, the loader replaces the table (the tool logs schema differences).

## Reconciliation mode

Compare multiple source files and produce a reconciliation report (row counts, duplicate counts, detected columns, sample hash):

```bash
python scripts/load_to_duckdb.py --reconcile-sources data/sample_api_logs.csv,data/sample_api_logs.jsonl
```

Reconciliation artifacts (`reconciliation_report.json` and `.csv`) are written adjacent to the database (by default under `data/`).

## Standardization

- Canonicalization rules live in `scripts/load_to_duckdb.py` `standardize_df()`.
- Required canonical fields after standardization: `timestamp`, `endpoint`, `method`, `status`, `latency_ms`.
- The loader coerces `timestamp` to datetime, converts `latency_ms` and `status` to numeric, and populates `error_flag` when missing.

## Troubleshooting

- Missing required fields: inspect source column names and extend the `rename_map` in `standardize_df()`.
- Parquet read/write failures: install `pyarrow` (`pip install pyarrow`) or `fastparquet`.
- Schema mismatch: if replacing tables is not acceptable, modify loader logic to perform column-aligned appends or transformations.

## Best practices

- Maintain a canonical ingestion schema at the producer to minimize transformations during ingestion.
- Run reconciliation when ingesting the same logical dataset from multiple sources to detect divergence early.
- Add `request_id` and `correlation_id` at the producer level for better traceability.

For CI integration or additional automated checks, add unit tests for `standardize_df()` and CLI integration tests for `scripts/load_to_duckdb.py`.
