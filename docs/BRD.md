# Business Requirements Document (BRD)

## Executive Summary

This document defines the business requirements for the API Logs Analytics project. The objective is to provide stakeholders with reliable, actionable insights into API traffic, performance, and reliability by ingesting, transforming, and surfacing telemetry in dashboards and automated reports.

## Business Problem Statement

Modern services produce high-volume API logs, but teams lack a consistent, scalable pipeline and analytical layer to: (1) detect incidents quickly, (2) measure SLA adherence, (3) understand user journeys and cross-service traces, and (4) reconcile data from multiple sources. This project centralizes logs into DuckDB, computes derived metrics and views, and exposes dashboards and reports for engineering and product stakeholders.

## Objectives & Success Criteria

- Objective: Centralize and standardize API logs for analytics and alerting.
  - Success: Ingest >99% of produced logs for supported sources with schema mapping.
- Objective: Provide near-real-time incident detection and executive summaries.
  - Success: Detect major incidents (error spikes or latency spikes) within 5 minutes with >90% precision on simulated incidents.
- Objective: Provide measurable SLAs and healthy traffic definitions.
  - Success: Dashboards expose SLA metrics and historical baselines; stakeholders can export reconciliation reports.

## Stakeholders

- Product Manager — defines business metrics and prioritizes features.
- SRE / Ops — uses incident detection, alerts, and traces to respond to outages.
- Engineering Teams — use endpoint-level analytics to prioritize fixes.
- Data Analysts / BI — consume aggregated views and run ad-hoc queries.
- Executive / Business Owners — receive executive summaries and health scores.

## Functional Requirements

- Ingestion: Accept CSV, JSON, JSONL, and Parquet; standardize columns and coerce types (see `scripts/load_to_duckdb.py`).
- Storage: Persist canonical table `api_logs` and derived tables/views in `logs.duckdb`.
- Transform: Produce normalized tables/views: `traces`, `session_events`, `latency_percentiles`, `error_rates`, `anomaly_spikes`, `period_compare`, `incidents`, `sla_violations`.
- Dashboard: Streamlit UI with pages: Main Dashboard, Executive Summary, Data Quality Report.
- Export: Export summarized reports and Excel/CSV, and generate reconciliation reports (`reconciliation_report.json/csv`).
- Reconciliation: Compare multiple source files and report row counts, duplicates, and sample hashes.
- Incident Detection: Rolling-window detection (5m, 15m, 1h) for error/latency spikes and create `incidents` table/view.
- Trace Correlation: Group events by `correlation_id` to form traces and expose trace explorer.

## Data Requirements

- Required canonical fields: `timestamp`, `endpoint`, `method`, `status`, `latency_ms`.
- Optional fields to support features: `request_id`, `service_name`, `endpoint_template`, `user_id`, `session_id`, `correlation_id`, `client_ip`, `client_country`, `region`, `client_device`, `ingestion_time`.
- Types: `timestamp` → datetime; `status` → Int64 (nullable); `latency_ms` → numeric; `error_flag` → boolean.
- Frequency: Ingestion supports batch or streaming (near-real-time TTL 5 minutes for derived views recommended).
- Retention: Default raw retention 90 days; aggregated/rolled-up metrics kept 365 days (configurable).
- Reconciliation artifacts: store `reconciliation_report.json` and `reconciliation_report.csv` adjacent to DB.

## Assumptions & Constraints

- Assumes producers can emit at least the required canonical fields or that `standardize_df()` can map legacy names.
- DuckDB is used as the analytical store on the host file system; concurrency and very high ingest rates are constrained by local IO.
- Parquet handling requires `pyarrow` or `fastparquet` installed.
- The Streamlit dashboard is not intended as an enterprise-grade alerting system; integrate with monitoring/alerting for production incident responses.

## Timeline & Deliverables

- Week 1: Finalize schema and ingestion standardization. Deliverable: `scripts/load_to_duckdb.py` + unit tests for `standardize_df()`.
- Week 2: Build transform views and incident detection. Deliverable: `scripts/transform_duckdb.py` views and verification script.
- Week 3: Dashboard pages and executive summary automation. Deliverable: `dashboard.py` Streamlit app with export feature.
- Week 4: Reconciliation, QA, and handoff. Deliverable: reconciliation reports, documentation, runbook.

## Metrics Definitions (including "Healthy" Traffic)

The metrics below are recommended baseline definitions. Teams should adapt thresholds to reflect customer SLAs and service behavior.

- Requests: total number of API requests within the evaluation window.
- Error Rate: proportion of requests with `status >= 400`.
  - Baseline thresholds (example):
    - Excellent: Error Rate < 0.5%
    - Acceptable: 0.5%–1.5%
    - Investigate: > 1.5%
- Availability: computed as `1 - Error Rate` for user-facing APIs. Target: >= 99.9%.
- Latency (milliseconds): evaluated via percentiles on `latency_ms`.
  - Example targets:
    - p50: < 100 ms
    - p95: < 300 ms
    - p99: investigate if > 1000 ms
- Throughput (traffic volume): average requests per minute. Flag anomalies when deviation exceeds ±50% from a rolling 7-day baseline.
- SLA Violation: an endpoint or service is considered in violation when configured p95, error rate, or availability thresholds are breached.
- Incident (operational definition): e.g., rolling 5-minute error rate exceeds rolling 1-hour error rate by >10 percentage points and is >10% absolute, or rolling 5-minute latency > 1.5× the 1-hour latency and >200 ms.

## Use Cases / User Stories

- As an SRE, I want to be alerted when an endpoint's error rate spikes so I can investigate and mitigate outages.
- As a Product Manager, I want a weekly executive summary showing health score and top 3 issues so I can prioritize roadmap items.
- As an Engineer, I want to see endpoint-level p95/p99 latency and RPS so I can locate performance regressions after deployments.
- As a Data Analyst, I want reconciliation reports comparing CSV and JSONL sources so I can validate ingestion and detect missing data.
- As an Ops lead, I want session traces (by `correlation_id`) to understand cross-service request flows during incidents.

## Appendix: Example Health Score Calculation (illustrative)

- Health Score (0–100): start at 100, subtract up to 30 points for elevated error rate, subtract up to 30 points for elevated avg latency, clamp 0–100. (See `dashboard.py` `compute_health_score()` for a sample implementation.)
