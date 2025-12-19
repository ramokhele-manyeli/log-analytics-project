# ETL Process

Purpose: describe the ingestion and transformation pipeline for API logs, expected operational behavior, and error-handling procedures.

## Data flow (summary)

Source files (CSV/JSON/JSONL/Parquet) are read by `scripts/load_to_duckdb.py`, standardized, and persisted into the canonical `api_logs` table in `data/logs.duckdb`. Transformations and analytics views are materialized by `scripts/transform_duckdb.py`. The Streamlit dashboard (`dashboard.py`) reads the derived views to populate visualizations and exports.

## Step-by-step ETL process

1. Source collection
   - Supported sources: application services, log collectors, and batch exports in CSV, JSON, JSONL, or Parquet formats.
2. Load & standardize (`scripts/load_to_duckdb.py`)
   - Detect or accept a format override and read the source into a pandas DataFrame.
   - Normalize column names and types via `standardize_df()` (coerce `timestamp`, `status` → Int64, `latency_ms` → numeric, compute `error_flag` if missing).
   - Validate required fields. If missing required fields are detected, ingestion fails with a clear error for remediation.
   - Compare DataFrame schema with the existing `api_logs` table; append if identical, or replace the table and log the schema differences if configured to do so.
   - Verify row counts after ingestion.
3. Transform & materialize (`scripts/transform_duckdb.py`)
   - Create normalized tables: `users`, `sessions`, `endpoints`, `traces`, `session_events`.
   - Materialize analytical views: `latency_percentiles`, `error_rates`, `requests_per_hour`, `anomaly_spikes`, `period_compare`, `incidents`, and `sla_violations`.
4. Dashboard & exports (`dashboard.py`)
   - Streamlit reads DuckDB views to render dashboards and provides export features (Excel/CSV) and reconciliation artifacts.

## Error handling

- Input validation: `read_source()` provides explicit errors for unsupported formats; `standardize_df()` raises a `ValueError` if required canonical fields are absent.
- Schema mismatch: log DB vs DataFrame column differences. Replacement of existing tables is deliberate and recorded in logs.
- Transient failures: implement retry logic (recommendation: 3 attempts with exponential backoff) for IO and DuckDB connection errors.
- Poison records: non-critical parse errors are coerced to `NaT`/`NaN`; critical failures (e.g., unparseable `timestamp`) are logged for manual review.
- Operational alerts: write ingest errors to `ingest_errors.log` and surface repeated failures through the deployment's alerting mechanism.

## Data refresh schedule

- Batch mode (default): nightly ingestion (e.g., 02:00 local) or as part of scheduled ETL jobs.
- Near-real-time mode (optional): ingest and refresh derived views every 1–5 minutes where producer infrastructure supports streaming.
- Transform cadence: run `transform_duckdb.py` after ingestion completes (within a short window—5–10 minutes for near-real-time; post-nightly for batch loads).

## Operational recommendations

- Back up `data/logs.duckdb` regularly (daily snapshot) and retain reconciliation artifacts adjacent to the DB.
- Prefer additive schema changes to avoid destructive table replacements.
- Maintain unit tests for `standardize_df()` and integration tests using `scripts/create_sample_data.py`.