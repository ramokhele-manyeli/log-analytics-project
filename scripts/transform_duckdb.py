def create_incident_detection():
    conn = get_conn()
    # Rolling window metrics (5m, 15m, 1h) and incident detection
    conn.execute(f"""
        CREATE OR REPLACE TABLE incidents AS
        WITH base AS (
            SELECT *, date_trunc('minute', timestamp) AS minute
            FROM {LOGS_TABLE}
        ),
        metrics AS (
            SELECT
                minute,
                endpoint,
                COUNT(*) AS requests,
                AVG(CASE WHEN status >= 400 THEN 1 ELSE 0 END) AS error_rate,
                AVG(latency_ms) AS avg_latency
            FROM base
            GROUP BY minute, endpoint
        ),
        -- Rolling windows
        win_5m AS (
            SELECT
                endpoint,
                minute,
                error_rate,
                avg_latency,
                AVG(error_rate) OVER (PARTITION BY endpoint ORDER BY minute ROWS BETWEEN 11 PRECEDING AND CURRENT ROW) AS error_rate_rolling_1h,
                AVG(error_rate) OVER (PARTITION BY endpoint ORDER BY minute ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS error_rate_rolling_15m,
                AVG(error_rate) OVER (PARTITION BY endpoint ORDER BY minute ROWS BETWEEN 0 PRECEDING AND CURRENT ROW) AS error_rate_rolling_5m,
                AVG(avg_latency) OVER (PARTITION BY endpoint ORDER BY minute ROWS BETWEEN 11 PRECEDING AND CURRENT ROW) AS latency_rolling_1h,
                AVG(avg_latency) OVER (PARTITION BY endpoint ORDER BY minute ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS latency_rolling_15m,
                AVG(avg_latency) OVER (PARTITION BY endpoint ORDER BY minute ROWS BETWEEN 0 PRECEDING AND CURRENT ROW) AS latency_rolling_5m
            FROM metrics
        ),
        flagged AS (
            SELECT
                *,
                (error_rate_rolling_5m > error_rate_rolling_1h + 0.10 AND error_rate_rolling_5m > 0.10) AS error_spike,
                (latency_rolling_5m > latency_rolling_1h * 1.5 AND latency_rolling_5m > 200) AS latency_spike
            FROM win_5m
        ),
        incidents_raw AS (
            SELECT
                ROW_NUMBER() OVER (ORDER BY minute) AS incident_id,
                minute AS start_time,
                endpoint,
                CASE WHEN error_spike THEN 'error_rate_spike' WHEN latency_spike THEN 'latency_spike' END AS reason
            FROM flagged
            WHERE error_spike OR latency_spike
        )
        SELECT * FROM incidents_raw
    """)
    conn.close()
import duckdb
import os

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_FILE = os.path.join(PROJECT_ROOT, "data", "logs.duckdb")

# Table and view names
LOGS_TABLE = "api_logs"
USERS_TABLE = "users"
SESSIONS_TABLE = "sessions"
ENDPOINTS_TABLE = "endpoints"
TRACES_TABLE = "traces"
SESSION_EVENTS_TABLE = "session_events"

# Connect to DuckDB
def get_conn():
    return duckdb.connect(DB_FILE)

def normalize_tables():
    conn = get_conn()
    
    # Users table
    conn.execute(f"""
        CREATE OR REPLACE TABLE {USERS_TABLE} AS
        SELECT DISTINCT user_id
        FROM {LOGS_TABLE}
        WHERE user_id IS NOT NULL
    """)
    
    # Sessions table
    conn.execute(f"""
        CREATE OR REPLACE TABLE {SESSIONS_TABLE} AS
        SELECT DISTINCT session_id, user_id, MIN(timestamp) AS session_start
        FROM {LOGS_TABLE}
        WHERE session_id IS NOT NULL
        GROUP BY session_id, user_id
    """)
    
    # Endpoints table - use 'method' instead of 'http_method'
    conn.execute(f"""
        CREATE OR REPLACE TABLE {ENDPOINTS_TABLE} AS
        SELECT DISTINCT endpoint, method
        FROM {LOGS_TABLE}
    """)
    
    # Traces table: group by correlation_id for multi-service correlation
    conn.execute(f"""
        CREATE OR REPLACE TABLE {TRACES_TABLE} AS
        SELECT correlation_id, 
               array_agg(request_id ORDER BY timestamp) AS request_ids,
               array_agg(service_name ORDER BY timestamp) AS services,
               MIN(timestamp) AS trace_start, 
               MAX(timestamp) AS trace_end,
               COUNT(*) AS trace_length
        FROM {LOGS_TABLE}
        WHERE correlation_id IS NOT NULL
        GROUP BY correlation_id
    """)
    
    # Session events: ordered request sequences per session
    conn.execute(f"""
        CREATE OR REPLACE TABLE {SESSION_EVENTS_TABLE} AS
        SELECT session_id, 
               user_id, 
               array_agg(request_id ORDER BY timestamp) AS request_sequence,
               array_agg(endpoint ORDER BY timestamp) AS endpoints,
               array_agg(status ORDER BY timestamp) AS statuses,
               MIN(timestamp) AS session_start, 
               MAX(timestamp) AS session_end,
               COUNT(*) AS session_length
        FROM {LOGS_TABLE}
        WHERE session_id IS NOT NULL
        GROUP BY session_id, user_id
    """)
    
    conn.close()

def create_metrics_views():
    conn = get_conn()
    
    # Latency percentiles - use 'latency_ms' instead of 'response_time_ms'
    conn.execute(f"""
        CREATE OR REPLACE VIEW latency_percentiles AS
        SELECT
            endpoint,
            method,
            approx_quantile(latency_ms, 0.5) AS p50,
            approx_quantile(latency_ms, 0.95) AS p95,
            approx_quantile(latency_ms, 0.99) AS p99
        FROM {LOGS_TABLE}
        GROUP BY endpoint, method
    """)
    
    # Error rates - use 'status' instead of 'status_code'
    conn.execute(f"""
        CREATE OR REPLACE VIEW error_rates AS
        SELECT
            endpoint,
            method,
            COUNT(*) FILTER (WHERE status >= 400) * 1.0 / COUNT(*) AS error_rate
        FROM {LOGS_TABLE}
        GROUP BY endpoint, method
    """)
    
    # Requests per hour
    conn.execute(f"""
        CREATE OR REPLACE VIEW requests_per_hour AS
        SELECT
            date_trunc('hour', timestamp) AS hour,
            endpoint,
            COUNT(*) AS requests
        FROM {LOGS_TABLE}
        GROUP BY hour, endpoint
    """)
    
    # Anomaly detection: spikes in errors or latency (3-sigma rule)
    # Use 'latency_ms' and 'status' with corrected column names
    conn.execute(f"""
        CREATE OR REPLACE VIEW anomaly_spikes AS
        WITH hourly AS (
            SELECT date_trunc('hour', timestamp) AS hour,
                   COUNT(*) AS requests,
                   AVG(latency_ms) AS avg_latency,
                   STDDEV_POP(latency_ms) AS std_latency,
                   AVG(CASE WHEN status >= 400 THEN 1 ELSE 0 END) AS error_rate
            FROM {LOGS_TABLE}
            GROUP BY hour
        ),
        stats AS (
            SELECT AVG(requests) AS mean_req, 
                   STDDEV_POP(requests) AS std_req,
                   AVG(avg_latency) AS mean_lat, 
                   STDDEV_POP(avg_latency) AS std_lat
            FROM hourly
        ),
        ensure_row AS (
            SELECT * FROM hourly
            UNION ALL
            SELECT NULL AS hour, 0 AS requests, 0.0 AS avg_latency, 0.0 AS std_latency, 0.0 AS error_rate
            WHERE NOT EXISTS (SELECT 1 FROM hourly)
        )
        SELECT 
            COALESCE(h.hour, TIMESTAMP '2000-01-01 00:00:00') AS hour,
            COALESCE(h.requests, 0) AS requests,
            COALESCE(h.avg_latency, 0.0) AS avg_latency,
            COALESCE(h.std_latency, 0.0) AS std_latency,
            COALESCE(h.error_rate, 0.0) AS error_rate,
            (COALESCE(h.requests, 0) > s.mean_req + 3 * s.std_req) AS volume_spike,
            (COALESCE(h.error_rate, 0.0) > 0.05) AS error_spike,
            (COALESCE(h.avg_latency, 0.0) > s.mean_lat + 3 * s.std_lat) AS latency_spike
        FROM ensure_row h CROSS JOIN stats s
    """)
    
    # Time-travel: compare current vs previous period (last 7d vs prior 7d)
    # Use 'latency_ms' and 'status'
    # Use date_trunc instead of CAST for timestamp to date conversion
    conn.execute(f"""
        CREATE OR REPLACE VIEW period_compare AS
        WITH base AS (
            SELECT *, date_trunc('day', timestamp) AS day
            FROM {LOGS_TABLE}
        ),
        max_day AS (
            SELECT MAX(day) AS max_d FROM base
        ),
        curr AS (
            SELECT COUNT(*) AS requests, 
                   AVG(latency_ms) AS avg_latency,
                   AVG(CASE WHEN status >= 400 THEN 1 ELSE 0 END) AS error_rate
            FROM base, max_day
            WHERE day >= max_d - INTERVAL 6 DAY
        ),
        prev AS (
            SELECT COUNT(*) AS requests, 
                   AVG(latency_ms) AS avg_latency,
                   AVG(CASE WHEN status >= 400 THEN 1 ELSE 0 END) AS error_rate
            FROM base, max_day
            WHERE day >= max_d - INTERVAL 13 DAY 
              AND day < max_d - INTERVAL 6 DAY
        ),
        ensure_curr AS (
            SELECT * FROM curr
            UNION ALL
            SELECT 0 AS requests, 0.0 AS avg_latency, 0.0 AS error_rate WHERE NOT EXISTS (SELECT 1 FROM curr)
        ),
        ensure_prev AS (
            SELECT * FROM prev
            UNION ALL
            SELECT 0 AS requests, 0.0 AS avg_latency, 0.0 AS error_rate WHERE NOT EXISTS (SELECT 1 FROM prev)
        )
        SELECT 'current' AS period, requests, avg_latency, error_rate FROM ensure_curr
        UNION ALL
        SELECT 'previous' AS period, requests, avg_latency, error_rate FROM ensure_prev
    """)
    
    conn.close()

def verify_tables_and_views():
    """Verify that all tables and views were created successfully"""
    conn = get_conn()
    
    print("\n=== Verification ===")
    
    # Check tables
    tables = [USERS_TABLE, SESSIONS_TABLE, ENDPOINTS_TABLE, TRACES_TABLE, SESSION_EVENTS_TABLE]
    for table in tables:
        count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"Table '{table}': {count} rows")
    
    # Check views
    views = ['latency_percentiles', 'error_rates', 'requests_per_hour', 'anomaly_spikes', 'period_compare']
    for view in views:
        try:
            count = conn.execute(f"SELECT COUNT(*) FROM {view}").fetchone()[0]
            print(f"View '{view}': {count} rows")
        except Exception as e:
            print(f"View '{view}': ERROR - {e}")
    
    conn.close()


def create_sla_definitions():
    conn = get_conn()
    # Example SLA definitions: endpoint, metric, threshold
    conn.execute(f"""
        CREATE OR REPLACE TABLE sla_definitions AS SELECT * FROM (
            VALUES
                ('/items', 'error_rate', 0.02),
                ('/items', 'p95_latency', 250),
                ('/search', 'error_rate', 0.03),
                ('/search', 'p95_latency', 400),
                ('/auth/login', 'error_rate', 0.05),
                ('/auth/login', 'p95_latency', 300),
                ('/auth/refresh', 'error_rate', 0.05),
                ('/auth/refresh', 'p95_latency', 200),
                ('/suggest', 'error_rate', 0.04),
                ('/suggest', 'p95_latency', 200),
                ('/health', 'error_rate', 0.01),
                ('/health', 'p95_latency', 50)
        ) AS t(endpoint, metric, threshold)
    """)
    conn.close()

def create_sla_violations_view():
    conn = get_conn()
    # Calculate daily error rate and p95 latency per endpoint
    conn.execute(f"""
        CREATE OR REPLACE VIEW sla_violations AS
        WITH daily_metrics AS (
            SELECT
                date_trunc('day', timestamp) AS day,
                endpoint,
                AVG(CASE WHEN status >= 400 THEN 1 ELSE 0 END) AS error_rate,
                approx_quantile(latency_ms, 0.95) AS p95_latency
            FROM {LOGS_TABLE}
            GROUP BY day, endpoint
        ),
        error_sla AS (
            SELECT d.day, d.endpoint, 'error_rate' AS metric, d.error_rate AS value, s.threshold
            FROM daily_metrics d
            JOIN sla_definitions s ON d.endpoint = s.endpoint AND s.metric = 'error_rate'
        ),
        latency_sla AS (
            SELECT d.day, d.endpoint, 'p95_latency' AS metric, d.p95_latency AS value, s.threshold
            FROM daily_metrics d
            JOIN sla_definitions s ON d.endpoint = s.endpoint AND s.metric = 'p95_latency'
        ),
        all_sla AS (
            SELECT * FROM error_sla UNION ALL SELECT * FROM latency_sla
        )
        SELECT * FROM all_sla WHERE value > threshold
    """)
    conn.close()

def run_all():
    print("Creating normalized tables...")
    normalize_tables()
    print("Creating metrics views...")
    create_metrics_views()
    print("Creating SLA definitions...")
    create_sla_definitions()
    print("Creating SLA violations view...")
    create_sla_violations_view()
    print("Creating incident detection table...")
    create_incident_detection()
    verify_tables_and_views()
    print("\n✓ Normalization, metrics views, SLA, and incident detection created successfully.")

if __name__ == "__main__":
    run_all()