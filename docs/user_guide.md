# Dashboard User Guide

This guide explains how to use the Streamlit dashboard, interpret key metrics, and troubleshoot common issues. It targets SREs, engineers, product managers, and analysts.

## Access and Launch

- Prerequisites: Python 3.8+ and project dependencies installed from `requirements.txt`.
- To run locally:

```bash
pip install -r requirements.txt
streamlit run dashboard.py
```

## Pages Overview

- Main Dashboard — Operational view containing KPIs (Total Requests, Error Rate, Average Latency, P95/P99), time-series with anomaly markers, endpoint health ranking, endpoint deep dives, trace exploration, and session summaries.
- Executive Summary — High-level automated insights, top issues, narrative summary, traffic health score, and prioritized recommendations for stakeholders.
- Data Quality Report — Reconciliation results, schema validation, and data quality alerts with suggested remediation steps.

## Common Workflows

- Apply time filters: use the sidebar `Date Range` selector to scope analyses to the desired window.
- Investigate an endpoint: open the endpoint deep-dive to view percentiles, error samples, and example requests for that endpoint.
- Explore a trace: search by `correlation_id` to view multi-service request chains and timing details.
- Export results: use the Export action to generate an Excel workbook with summary, endpoint statistics, error logs, and raw data for offline analysis.

## Understanding Key Metrics

- Error Rate — Proportion of requests with `status >= 400`. Use this to prioritize reliability work and to trigger incident investigations.
- Latency Percentiles — p50, p95, and p99 show central tendency and tail latency. Tail percentiles (p95/p99) are critical for user experience.
- Health Score — Composite 0–100 score combining error rate and latency (lower scores indicate degraded health). See `dashboard.py` for implementation details.

## Troubleshooting

- Database not found: If the dashboard reports `Database file not found`, ingest sample data and create the DuckDB file:

```bash
python scripts/load_to_duckdb.py --input data/sample_api_logs.jsonl --db data/logs.duckdb --table api_logs
```

- Missing columns on ingestion: Inspect the source file column names and extend the `rename_map` in `scripts/load_to_duckdb.py` `standardize_df()` to map legacy or alternate names.

- Slow UI or long queries: Reduce the date window, or pre-materialize heavy views in `scripts/transform_duckdb.py` to improve dashboard responsiveness.

## Best Practices

- Use conservative date windows for interactive analysis.
- Run reconciliation (`--reconcile-sources`) when ingesting the same logical dataset from multiple files.
- Instrument producers with `request_id` and `correlation_id` to improve traceability.

## Getting Help

- For documentation updates or feature requests, edit the relevant file in `docs/` and open a pull request. Include screenshots or example queries when relevant.
