# API Logs Analytics

One-line: Centralized API logs ingestion, analytics, and incident detection with DuckDB and Streamlit.

![Build](https://img.shields.io/badge/status-draft-yellow) ![Python](https://img.shields.io/badge/python-3.8%2B-blue) ![DuckDB](https://img.shields.io/badge/store-duckdb-lightgrey)

## Architecture (summary)

Data flows from producers or exported files (CSV/JSON/JSONL/Parquet) into the ingestion utility `scripts/load_to_duckdb.py`, which standardizes events and persists them to the canonical `api_logs` table in `data/logs.duckdb`. The transformation script `scripts/transform_duckdb.py` materializes derived tables and views (traces, session_events, latency percentiles, error rates, anomalies). The Streamlit application (`dashboard.py`) reads these views to provide visualizations and exports for stakeholders.

## Data model (summary)

- `api_logs` — canonical event table: `timestamp`, `ingestion_time`, `request_id`, `service_name`, `endpoint`, `endpoint_template`, `method`, `status`, `latency_ms`, `correlation_id`, `user_id`, `session_id`, and contextual metadata (client IP, country, device).
- `traces` — aggregated multi-service traces keyed by `correlation_id` with request id sequences and timing.
- `session_events` — ordered request sequences per `session_id` with session-level aggregates.

For a detailed field-level reference, see the Data Dictionary: `docs/data_dictionary.md`.

```bash
pip install -r requirements.txt && python scripts/load_to_duckdb.py --input data/sample_api_logs.jsonl --db data/logs.duckdb --table api_logs && streamlit run dashboard.py
```

## Architecture
![Architecture](image.png)

Paste the above into a Mermaid renderer to visualize the architecture.

## Data Model (ERD — Mermaid)
![ERD](image.png)

## Key Insights (sample)

- Peak error spikes occur during regional deploy windows; p99 latency increases correlate with increased 5xx rates.
- A small subset of endpoints (~5%) accounts for >50% of SLA violations in simulated data.
- Traces with missing `correlation_id` complicate cross-service debugging — recommend producer instrumentation improvements.

## Documentation

- Business Requirements: [docs/BRD.md](docs/BRD.md)
- Data Dictionary: [docs/data_dictionary.md](docs/data_dictionary.md)
- ETL Process: [docs/etl_process.md](docs/etl_process.md)
- User Guide: [docs/user_guide.md](docs/user_guide.md)

## Future Enhancements

- Add CI tests for ingestion and `standardize_df()`.
- Integrate push alerts (PagerDuty/Slack) for incidents.
- Add dashboard auth and role-based views for production use.
- Support cloud-backed analytical store for high-throughput environments.

## Contact
- Ramokhele Manyeli — https://www.linkedin.com/in/ramokhele-manyeli-98b37b265

- **Virtual environment**: Create and activate a local Python virtual environment before running any scripts. Example commands:

	- Create:

		- Windows (PowerShell):

			```powershell
			python -m venv .venv
			```

		- macOS / Linux:

			```bash
			python3 -m venv .venv
			```

	- Activate:

		- Windows (PowerShell):

			```powershell
			.\.venv\Scripts\Activate.ps1
			```

		- Windows (cmd.exe):

			```cmd
			.\.venv\Scripts\activate.bat
			```

		- macOS / Linux:

			```bash
			source .venv/bin/activate
			```

- **Install dependencies**:

	```bash
	pip install -r requirements.txt
	```

- **Git ignore**: The project's `.gitignore` excludes common virtual environment folders (for example `.venv/`, `venv/`) and `__pycache__/`, so local environments and Python bytecode are not committed.
