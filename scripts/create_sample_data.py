import os
import pandas as pd
import json
from datetime import datetime

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(PROJECT_ROOT, "data")
os.makedirs(OUT_DIR, exist_ok=True)

rows = [
    {
        "timestamp": "2025-12-11T21:47:20.600",
        "ingestion_time": "2025-12-11T21:51:13.600",
        "request_id": "88859e91-f91f-4bb6-b47d-62cf5196dfa9",
        "service_name": "auth-service",
        "endpoint": "/auth/refresh",
        "method": "POST",
        "endpoint_template": "/auth/refresh",
        "status": 200,
        "latency_ms": 104,
        "log_level": "INFO",
        "user_id": None,
        "session_id": None,
        "client_ip": "78.227.77.17",
        "client_country": "US",
        "region": "NA",
        "client_device": "desktop",
        "user_type": "guest",
        "correlation_id": None,
        "hour_of_day": 21,
        "error_flag": False,
        "latency_bucket": "medium",
        "is_peak_hour": False,
        "cumulative_user_requests": 0,
        "error_message": None,
    },
    {
        "timestamp": "2025-12-11T21:47:20.600",
        "ingestion_time": "2025-12-11T21:48:42.600",
        "request_id": "7dca4ce1-960d-49ae-88a4-aa036fcfa59e",
        "service_name": "search-service",
        "endpoint": "/suggest",
        "method": "GET",
        "endpoint_template": "/suggest",
        "status": 200,
        "latency_ms": 30,
        "log_level": "INFO",
        "user_id": "user_207",
        "session_id": None,
        "client_ip": "154.113.86.140",
        "client_country": "US",
        "region": "NA",
        "client_device": "desktop",
        "user_type": "admin",
        "correlation_id": None,
        "hour_of_day": 21,
        "error_flag": False,
        "latency_bucket": "fast",
        "is_peak_hour": False,
        "cumulative_user_requests": 1,
        "error_message": None,
    },
    {
        "timestamp": "2025-12-11T21:47:20.600",
        "ingestion_time": "2025-12-11T21:50:08.600",
        "request_id": "8e3a7cab-77a9-488d-babf-95bc4b34dde3",
        "service_name": "auth-service",
        "endpoint": "/auth/login",
        "method": "POST",
        "endpoint_template": "/auth/login",
        "status": 200,
        "latency_ms": 86,
        "log_level": "INFO",
        "user_id": None,
        "session_id": None,
        "client_ip": "194.150.37.141",
        "client_country": "GB",
        "region": "EU",
        "client_device": "mobile",
        "user_type": "registered",
        "correlation_id": None,
        "hour_of_day": 21,
        "error_flag": False,
        "latency_bucket": "fast",
        "is_peak_hour": False,
        "cumulative_user_requests": 0,
        "error_message": None,
    }
]

df = pd.DataFrame(rows)

# JSONL
jsonl_path = os.path.join(OUT_DIR, "sample_api_logs.jsonl")
with open(jsonl_path, "w", encoding="utf-8") as f:
    for rec in rows:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")

# JSON (array)
json_path = os.path.join(OUT_DIR, "sample_api_logs.json")
with open(json_path, "w", encoding="utf-8") as f:
    json.dump(rows, f, indent=2)

# CSV
csv_path = os.path.join(OUT_DIR, "sample_api_logs.csv")
df.to_csv(csv_path, index=False)

# Parquet
parquet_path = os.path.join(OUT_DIR, "sample_api_logs.parquet")
try:
    df.to_parquet(parquet_path, index=False)
except Exception:
    # If parquet engine not available, still create CSV/JSON files and warn
    print("Warning: could not write parquet file - pyarrow or fastparquet may not be installed.")

print("Created sample files:")
print(" - ", jsonl_path)
print(" - ", json_path)
print(" - ", csv_path)
print(" - ", parquet_path)
