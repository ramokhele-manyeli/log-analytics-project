
# Data Dictionary

This document provides a concise reference for canonical tables, field definitions, types, constraints, example values, and upstream source systems used by the API Logs Analytics project.

## Canonical Tables

Table: `api_logs` (canonical event table)
- Purpose: standardized representation of API requests used for analytics, alerts, and downstream materializations.
- Key fields:
  - `timestamp` (datetime, required): Event timestamp. Example: `2025-12-11T21:47:20.600`.
  - `ingestion_time` (datetime, nullable): Time of ingestion into the pipeline.
  - `request_id` (string, nullable): Producer-supplied unique request identifier.
  - `service_name` (string): Logical service name (e.g., `auth-service`).
  - `endpoint` (string): Full request path (e.g., `/auth/login`).
  - `endpoint_template` (string, recommended): Template used for grouping endpoints.
  - `method` (string): HTTP method (e.g., `GET`, `POST`).
  - `status` (Int64 nullable): HTTP status code.
  - `latency_ms` (numeric): Response latency in milliseconds.
  - `error_flag` (boolean): Derived; `True` when `status >= 400`.
  - `correlation_id` (string, nullable): Trace correlation token.
  - `user_id`, `session_id` (string, nullable): User and session identifiers.
  - `client_ip`, `client_country`, `region`, `client_device`, `user_type` (optional): Contextual metadata.

Table: `traces`
- Purpose: aggregated multi-service traces keyed by `correlation_id`.
- Fields: `correlation_id`, `request_ids` (array), `services` (array), `trace_start`, `trace_end`, `trace_length`.

Table: `session_events`
- Purpose: ordered request sequences per `session_id` for session analysis.
- Fields: `session_id`, `user_id`, `request_sequence` (array), `endpoints` (array), `statuses` (array), `session_start`, `session_end`, `session_length`.

Views (computed from `api_logs`): `latency_percentiles`, `error_rates`, `anomaly_spikes`, `period_compare`, `incidents`, `sla_violations`.

## Field-level Definitions (technical + business)

- `timestamp`
  - Technical: stored as datetime (UTC). Required after standardization.
  - Business: event occurrence time used for windowing and SLA calculations.

- `status`
  - Technical: integer (nullable `Int64`).
  - Business: HTTP response code; `status >= 400` indicates an error.

- `latency_ms`
  - Technical: numeric (ms). Non-negative when present.
  - Business: primary performance metric for SLA and percentile calculations.

- `correlation_id`
  - Technical: string used to join multi-service events into traces.
  - Business: enables end-to-end tracing across services.

(See `scripts/load_to_duckdb.py` `standardize_df()` for canonicalization and rename logic.)

## Types & Constraints (summary)

- `timestamp`: datetime, required after ingestion.
- `ingestion_time`: datetime, nullable.
- `request_id`: string, nullable.
- `status`: Int64, nullable.
- `latency_ms`: numeric (float/int), >= 0 when present.
- `error_flag`: boolean, derived if missing.

## Example row

Field | Example
---|---
`timestamp` | 2025-12-11T21:47:20.600
`service_name` | auth-service
`endpoint` | /auth/login
`method` | POST
`status` | 200
`latency_ms` | 86
`user_id` | user_207

## Source systems and pipeline components

- Supported sources: application logs (JSONL/JSON/CSV) and Parquet exports for batch ingestion.
- Components:
  - `scripts/load_to_duckdb.py` — ingestion and standardization.
  - `scripts/transform_duckdb.py` — transforms and materialized views.
  - `dashboard.py` — Streamlit visualization and exports.

---
_Update this document when schemas, types, or source systems change._
