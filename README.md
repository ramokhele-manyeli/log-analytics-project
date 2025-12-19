# API Logs Analytics

Centralized API logs ingestion and analytics using DuckDB and Streamlit.

## What this project provides

- Scripts to generate and ingest sample API events into a local DuckDB (`scripts/create_sample_data.py`, `scripts/load_to_duckdb.py`).
- Transformation and materialized views for analysis (`scripts/transform_duckdb.py`).
- A Streamlit dashboard (`dashboard.py`) for interactive exploration, exports, and basic incident/SLA detection.
- Documentation in `docs/` describing the data model and ETL process.

## Quick start

1. Create and activate a virtual environment:

   - Windows (PowerShell):

     ```powershell
     python -m venv .venv
     .\.venv\Scripts\Activate.ps1
     ```

   - macOS / Linux:

     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     ```

2. Install dependencies and run the pipeline:

   ```bash
   pip install -r requirements.txt
   python scripts/load_to_duckdb.py --input data/sample_api_logs.jsonl --db data/logs.duckdb --table api_logs
   python scripts/transform_duckdb.py
   streamlit run dashboard.py
   ```

## Documentation

- Business Requirements: [docs/BRD.md](docs/BRD.md)
- Data Dictionary: [docs/data_dictionary.md](docs/data_dictionary.md)
- ETL Process: [docs/etl_process.md](docs/etl_process.md)
- User Guide: [docs/user_guide.md](docs/user_guide.md)

## Contact

- Ramokhele Manyeli — https://www.linkedin.com/in/ramokhele-manyeli-98b37b265

## Notes

- The repository `.gitignore` excludes local virtual environments (for example `.venv/`, `venv/`) and `__pycache__/` so local artifacts are not committed.
