import streamlit as st
import duckdb
import pandas as pd
import numpy as np
import altair as alt
from datetime import timedelta, datetime
import os
import io
import openpyxl
from openpyxl.styles import Font, PatternFill, Border, Side
from openpyxl.utils.dataframe import dataframe_to_rows
from openpyxl.chart import BarChart, Reference
import logging
import math

# --- Path Setup ---
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(PROJECT_ROOT) == "log-analytics-project":
    DATA_DIR = os.path.join(PROJECT_ROOT, "data")
else:
    DATA_DIR = os.path.join(os.path.dirname(PROJECT_ROOT), "data")
DB_FILE = os.path.join(DATA_DIR, "logs.duckdb")

LOGS_TABLE = "api_logs"

st.set_page_config(page_title="API Logs", layout="wide", initial_sidebar_state="expanded")

# --- Session State Initialization ---
if 'initialized' not in st.session_state:
    st.session_state.initialized = True
    st.session_state.page = "Main Dashboard"

# --- Logging Setup ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)
log = logging.getLogger("dashboard")

# --- Altair rendering helper to avoid Vega-Lite version mismatch warnings ---
def render_chart(chart, target_schema_url="https://vega.github.io/schema/vega-lite/v5.9.3.json"):
    try:
        spec = chart.to_dict()
        # override schema to the Streamlit-bundled Vega-Lite version to avoid mismatch warnings
        spec["$schema"] = target_schema_url
        st.vega_lite_chart(spec, width='stretch')
    except Exception:
        # fallback to the original altair renderer
        try:
                st.altair_chart(chart, width='stretch')
        except Exception as e:
            log.warning(f"Could not render chart: {e}")

# --- Data Validation Function ---
def validate_dataframe(df, name="DataFrame", required_columns=None):
    """Validate dataframe for chart rendering.

    Parameters
    - df: DataFrame to validate
    - name: friendly name for logs
    - required_columns: list of columns that must contain at least one finite/non-null value
    """
    if df is None:
        log.warning(f"{name} is None")
        return False
    if df.empty:
        log.warning(f"{name} is empty")
        return False

    # Replace infinite values in numeric columns and coerce to NaN
    numeric_cols = df.select_dtypes(include=[np.number]).columns
    for col in numeric_cols:
        inf_mask = np.isinf(df[col])
        inf_count = int(inf_mask.sum())
        if inf_count > 0:
            log.warning(f"{name}['{col}'] contains {inf_count} infinite values; replacing with NaN")
            df.loc[inf_mask, col] = np.nan

    # If specific columns are required, ensure they exist and have at least one finite value
    if required_columns:
        for col in required_columns:
            if col not in df.columns:
                log.warning(f"{name} missing required column: {col}")
                return False
            # For numeric columns, require at least one finite value
            if pd.api.types.is_numeric_dtype(df[col].dtype):
                if df[col].dropna().shape[0] == 0:
                    log.warning(f"{name}['{col}'] has no valid numeric values")
                    return False
            else:
                if df[col].dropna().shape[0] == 0:
                    log.warning(f"{name}['{col}'] has no valid values")
                    return False

    # As a fallback, ensure there is at least one non-null value in the dataframe
    if df.dropna(how='all').empty:
        log.warning(f"{name} has no non-null rows after cleaning")
        return False

    return True

# --- DuckDB Data Loaders ---
@st.cache_data(ttl=300)
def load_table(query, db_path=DB_FILE):
    try:
        conn = duckdb.connect(db_path, read_only=True)
        result = conn.execute(query).fetchdf()
        conn.close()

        # Coerce common time-like columns to datetime to avoid Vega/Altair extent warnings
        if result is None or result.empty:
            return result

        for col in result.columns:
            lname = col.lower()
            if (
                'timestamp' in lname
                or 'time' in lname
                or lname.endswith('_start')
                or lname.endswith('_end')
                or lname in ('hour', 'day')
            ):
                try:
                    result[col] = pd.to_datetime(result[col], errors='coerce')
                except Exception:
                    # leave as-is if conversion fails
                    pass

        # Coerce numeric columns commonly used in charts
        if 'latency_ms' in result.columns:
            result['latency_ms'] = pd.to_numeric(result['latency_ms'], errors='coerce')
        if 'status' in result.columns:
            try:
                result['status'] = pd.to_numeric(result['status'], errors='coerce').astype('Int64')
            except Exception:
                result['status'] = pd.to_numeric(result['status'], errors='coerce')
        if 'error_flag' in result.columns:
            # ensure boolean-like
            try:
                result['error_flag'] = result['error_flag'].fillna(False).astype(bool)
            except Exception:
                result['error_flag'] = result['error_flag'].astype(bool, errors='ignore')

        # Replace infinities with NaN in numeric columns
        num_cols = result.select_dtypes(include=[np.number]).columns
        result[num_cols] = result[num_cols].replace([np.inf, -np.inf], np.nan)

        return result
    except Exception as e:
        st.error(f"Database error: {e}")
        log.error(f"Database error: {e}")
        return None

if not os.path.exists(DB_FILE):
    st.error(f"Database file not found at: {DB_FILE}")
    st.info("Please run: python scripts/load_to_duckdb.py")
    st.stop()

# --- Load Data Once ---
df = load_table(f"SELECT * FROM {LOGS_TABLE}")
period_df = load_table("SELECT * FROM period_compare")
anomaly_df = load_table("SELECT * FROM anomaly_spikes")
sla_df = load_table("SELECT * FROM sla_violations WHERE day >= date_trunc('day', CURRENT_DATE - INTERVAL 30 DAY)")
traces_df = load_table("SELECT * FROM traces")
session_events_df = load_table("SELECT * FROM session_events")

if df is None or df.empty:
    st.error("Could not load data from database.")
    st.stop()

# --- Sidebar Navigation ---
st.sidebar.title("Navigation")
page = st.sidebar.radio(
    "Go to",
    ("Main Dashboard", "Executive Summary", "Data Quality Report")
)

# --- Executive Summary Logic ---
def get_top_performance_issues(df, anomaly_df, sla_df):
    issues = []
    if anomaly_df is not None and not anomaly_df.empty:
        error_spikes = anomaly_df[anomaly_df["error_spike"] == True]
        if not error_spikes.empty:
            worst = error_spikes.sort_values("error_rate", ascending=False).iloc[0]
            issues.append(f"High error spike detected on {worst['hour']} (error rate: {worst['error_rate']:.2%}).")
    if sla_df is not None and not sla_df.empty:
        for _, row in sla_df.head(2).iterrows():
            issues.append(f"SLA violation: {row['endpoint']} {row['metric']} ({row['value']:.2f}) > threshold ({row['threshold']}).")
    if anomaly_df is not None and not anomaly_df.empty:
        latency_spikes = anomaly_df[anomaly_df["latency_spike"] == True]
        if not latency_spikes.empty:
            worst = latency_spikes.sort_values("avg_latency", ascending=False).iloc[0]
            issues.append(f"Latency spike detected on {worst['hour']} (avg latency: {int(worst['avg_latency'])} ms).")
    if not issues:
        issues.append("No major performance issues detected in the last period.")
    return issues[:3]

def generate_narrative(period_df, issues):
    if period_df is not None and len(period_df) == 2:
        curr, prev = period_df.iloc[0], period_df.iloc[1]
        req_diff = curr.requests - prev.requests
        err_diff = curr.error_rate - prev.error_rate
        lat_diff = curr.avg_latency - prev.avg_latency
        trend = []
        if err_diff > 0.01:
            trend.append(f"Error rate increased by {err_diff:.2%} compared to previous week.")
        elif err_diff < -0.01:
            trend.append(f"Error rate decreased by {abs(err_diff):.2%} compared to previous week.")
        if lat_diff > 20:
            trend.append(f"Average latency increased by {int(lat_diff)} ms.")
        elif lat_diff < -20:
            trend.append(f"Average latency decreased by {abs(int(lat_diff))} ms.")
        if req_diff > 0:
            trend.append(f"Traffic volume increased by {req_diff} requests.")
        elif req_diff < 0:
            trend.append(f"Traffic volume decreased by {abs(req_diff)} requests.")
        if not trend:
            trend.append("No significant changes detected week-over-week.")
        return " ".join(trend)
    else:
        return "Insufficient data for week-over-week comparison."

def compute_health_score(df):
    if df.empty:
        return 0
    error_rate = df["error_flag"].mean()
    avg_latency = df["latency_ms"].mean()
    score = 100
    score -= min(error_rate * 100, 30)
    score -= min((avg_latency - 100) / 10, 30) if avg_latency > 100 else 0
    score = max(0, min(100, int(score)))
    return score

def get_recommendations(issues):
    recs = []
    for issue in issues:
        if "error spike" in issue:
            recs.append("Investigate recent error spikes and review related deployments or incidents.")
        elif "SLA violation" in issue:
            recs.append("Review endpoints with SLA violations and optimise error handling or performance.")
        elif "Latency spike" in issue:
            recs.append("Analyse latency spikes for possible backend bottlenecks or external dependencies.")
    if not recs:
        recs.append("System is healthy. Continue monitoring for anomalies.")
    return recs

def arrow(val):
    if val > 0: return "↑"
    if val < 0: return "↓"
    return "→"

# Formatting helpers to avoid casting NaN to int and to display N/A when values are missing
def fmt_int_with_commas_or_na(val):
    if val is None or (isinstance(val, float) and math.isnan(val)) or pd.isna(val):
        return "N/A"
    try:
        return f"{int(val):,}"
    except Exception:
        return "N/A"

def fmt_change_int_or_na(val):
    if val is None or (isinstance(val, float) and math.isnan(val)) or pd.isna(val):
        return "N/A"
    try:
        return f"{int(val):,}"
    except Exception:
        return "N/A"

def fmt_int_ms_or_na(val):
    if val is None or (isinstance(val, float) and math.isnan(val)) or pd.isna(val):
        return "N/A"
    try:
        return f"{int(val)} ms"
    except Exception:
        return "N/A"

def fmt_pct_or_na(val):
    if val is None or (isinstance(val, float) and math.isnan(val)) or pd.isna(val):
        return "N/A"
    try:
        return f"{val:.2%}"
    except Exception:
        return "N/A"

def show_executive_summary(df, period_df, anomaly_df, sla_df):
    st.title("Executive Summary")
    st.header("Automated Insights")
    issues = get_top_performance_issues(df, anomaly_df, sla_df)
    narrative = generate_narrative(period_df, issues)
    health_score = compute_health_score(df)
    recs = get_recommendations(issues)

    if period_df is not None and len(period_df) == 2:
        curr, prev = period_df.iloc[0], period_df.iloc[1]
        req_diff = curr.requests - prev.requests
        err_diff = curr.error_rate - prev.error_rate
        lat_diff = curr.avg_latency - prev.avg_latency
        c1, c2, c3 = st.columns(3)
        c1.metric("Requests (7d)", fmt_int_with_commas_or_na(curr.requests), f"{arrow(req_diff)} {fmt_change_int_or_na(req_diff)}")
        c2.metric("Error Rate", fmt_pct_or_na(curr.error_rate), f"{arrow(err_diff)} {fmt_pct_or_na(err_diff)}")
        c3.metric("Avg Latency", fmt_int_ms_or_na(curr.avg_latency), f"{arrow(lat_diff)} {fmt_int_ms_or_na(lat_diff)}")
    else:
        st.info("Not enough data for week-over-week comparison.")

    st.markdown("### Top 3 Performance Issues")
    for i, issue in enumerate(issues, 1):
        st.write(f"{i}. {issue}")

    st.markdown("### Automated Narrative")
    st.info(narrative)

    st.markdown("### Traffic Health Score")
    st.progress(health_score / 100)
    st.metric("Health Score", f"{health_score}/100")

    st.markdown("### Recommendations")
    for rec in recs:
        st.write(f"- {rec}")

    st.markdown("---")
    st.caption("Executive Summary generated automatically. Made by Ramokhele Manyeli © 2025")

# --- Main Dashboard Logic ---
def show_main_dashboard(df, period_df, anomaly_df, sla_df, traces_df, session_events_df):
    st.title("API Logs")
    
    # Debug information removed

    # --- Timeframe Selector ---
    st.sidebar.markdown("## Filters & Controls")
    st.sidebar.markdown("---")

    # Compute min/max dates from df
    min_dt = pd.to_datetime(df["timestamp"]).min()
    max_dt = pd.to_datetime(df["timestamp"]).max()

    # Sidebar date range selector
    dr = st.sidebar.date_input(
        "Date Range",
        value=(min_dt.date(), max_dt.date()),
        min_value=min_dt.date(),
        max_value=max_dt.date()
    )

    # Sidebar debug controls removed

    # Filter df by selected date range and assign to fdf
    if isinstance(dr, tuple) and len(dr) == 2:
        start_date, end_date = dr
    else:
        start_date = end_date = dr
    fdf = df[(pd.to_datetime(df["timestamp"]) >= pd.to_datetime(start_date)) & (pd.to_datetime(df["timestamp"]) <= pd.to_datetime(end_date) + pd.Timedelta(days=1))].copy()

    # Continued sidebar debug removed

    # --- SLA Compliance Section ---
    st.markdown("## SLA Compliance")
    sla_df_current = load_table("SELECT * FROM sla_violations WHERE day >= date_trunc('day', CURRENT_DATE - INTERVAL 30 DAY)")
    if sla_df_current is not None and not sla_df_current.empty:
        st.warning(f"SLA Violations in last 30 days: {len(sla_df_current)}")
        st.dataframe(sla_df_current, width='stretch', height=200)
    else:
        st.success("No SLA violations in the selected period.")

    # --- Active Incidents Table ---
    st.markdown("## Active Incidents (Last 24h)")
    incidents_df = load_table("SELECT * FROM incidents WHERE start_time >= date_trunc('hour', CURRENT_TIMESTAMP - INTERVAL 24 HOUR)")
    if incidents_df is not None and not incidents_df.empty:
        st.error(f"Active Incidents: {len(incidents_df)}")
        st.dataframe(incidents_df, width='stretch', height=200)
    else:
        st.success("No active incidents in the last 24 hours.")

    # --- Key Performance Indicators ---
    st.markdown("## Key Performance Indicators")
    total_requests = len(fdf)
    error_rate = fdf["error_flag"].mean() if total_requests else 0.0
    avg_latency = int(fdf["latency_ms"].mean()) if total_requests else 0
    p95 = int(np.percentile(fdf["latency_ms"], 95)) if total_requests else 0
    p99 = int(np.percentile(fdf["latency_ms"], 99)) if total_requests else 0

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Requests", f"{total_requests:,}")
    c2.metric("Error Rate", f"{error_rate:.2%}")
    c3.metric("Avg Latency", f"{avg_latency} ms")
    c4.metric("P95 / P99", f"{p95} / {p99} ms")

    # Period-over-period comparison
    if period_df is not None and len(period_df) == 2:
        st.markdown("#### 7-Day Period Comparison")
        curr, prev = period_df.iloc[0], period_df.iloc[1]
        st.write(pd.DataFrame({
            "Period": ["Current 7d", "Previous 7d"],
            "Requests": [fmt_int_with_commas_or_na(curr.requests), fmt_int_with_commas_or_na(prev.requests)],
            "Avg Latency": [fmt_int_ms_or_na(curr.avg_latency), fmt_int_ms_or_na(prev.avg_latency)],
            "Error Rate": [fmt_pct_or_na(curr.error_rate), fmt_pct_or_na(prev.error_rate)]
        }))

    st.markdown("---")

    # --- Endpoint Health Ranking ---
    st.markdown("## Endpoint Health Ranking")
    if total_requests:
        eps = fdf.groupby("endpoint_template").agg(
            requests=("request_id", "count"),
            error_rate=("error_flag", "mean"),
            avg_latency=("latency_ms", "mean"),
            p95=("latency_ms", lambda x: int(np.percentile(x, 95)) if len(x) else 0),
            p99=("latency_ms", lambda x: int(np.percentile(x, 99)) if len(x) else 0)
        ).reset_index()
        
        # Validate data before charting
        if validate_dataframe(eps, "endpoint stats", required_columns=["error_rate"]) and len(eps) > 0:
            # Highlight worst-performing endpoints (by error rate and latency)
            eps["Error Rank"] = eps["error_rate"].rank(method="min", ascending=False)
            eps["Latency Rank"] = eps["avg_latency"].rank(method="min", ascending=False)
            eps = eps.sort_values(["Error Rank", "Latency Rank"]).reset_index(drop=True)

            bar = alt.Chart(eps).mark_bar().encode(
                x=alt.X("error_rate:Q", axis=alt.Axis(format='.0%'), title="Error Rate"),
                y=alt.Y("endpoint_template:N", sort="-x", title=None),
                color=alt.condition(
                    alt.datum["Error Rank"] <= 3,
                    alt.value("#dc3545"),
                    alt.value("#28a745")
                ),
                tooltip=[
                    alt.Tooltip("endpoint_template", title="Endpoint"),
                    alt.Tooltip("requests", title="Requests"),
                    alt.Tooltip("error_rate:Q", format=".2%", title="Error Rate"),
                    alt.Tooltip("avg_latency", title="Avg Latency (ms)"),
                    alt.Tooltip("p95", title="P95 (ms)"),
                    alt.Tooltip("p99", title="P99 (ms)"),
                    alt.Tooltip("Error Rank", title="Error Rank"),
                    alt.Tooltip("Latency Rank", title="Latency Rank")
                ]
            ).properties(height=250)
            render_chart(bar)

            # Endpoint stats table, highlight worst
            eps_display = eps[["endpoint_template", "requests", "avg_latency", "p95", "p99", "error_rate", "Error Rank", "Latency Rank"]].copy()
            eps_display.columns = ["Endpoint", "Requests", "Avg Latency", "P95", "P99", "Error Rate", "Error Rank", "Latency Rank"]
            st.dataframe(eps_display.style.apply(lambda x: ["background-color: #f8d7da" if (x["Error Rank"] <= 3 or x["Latency Rank"] <= 3) else "" for _ in x], axis=1), width='stretch', height=300)
        else:
            st.warning("Insufficient endpoint data for visualization")
    else:
        st.info("No endpoint stats available.")

    st.markdown("---")

    # Main timeseries & anomaly spikes
    st.markdown("### Requests & Anomaly Detection")
    if total_requests:
        # Ensure timestamp is a datetime dtype for resampling
        fdf["timestamp"] = pd.to_datetime(fdf["timestamp"], errors='coerce')
        ts = (
            fdf.set_index("timestamp")
            .resample("1H")
            .agg(requests=("request_id", "count"), error_rate=("error_flag", "mean"))
            .reset_index()
        )
        ts["timestamp"] = pd.to_datetime(ts["timestamp"], errors='coerce')
        
        # VALIDATION: Check if timeseries data is valid
        if ts.empty or ts["requests"].isna().all():
            st.warning("Unable to generate timeseries data - insufficient data points")
        else:
            # Overlay anomaly spikes
            if anomaly_df is not None and not anomaly_df.empty:
                try:
                    anomaly_df_copy = anomaly_df.copy()
                    anomaly_df_copy["hour"] = pd.to_datetime(anomaly_df_copy["hour"])
                    ts = ts.merge(
                        anomaly_df_copy[["hour", "volume_spike", "error_spike", "latency_spike"]], 
                        left_on="timestamp", 
                        right_on="hour", 
                        how="left"
                    )
                    ts["spike_type"] = np.where(
                        ts["error_spike"].fillna(False), "error", 
                        np.where(ts["volume_spike"].fillna(False), "volume", 
                                np.where(ts["latency_spike"].fillna(False), "latency", "normal"))
                    )
                except Exception as e:
                    log.warning(f"Could not merge anomaly data: {e}")
                    ts["spike_type"] = "normal"
            else:
                ts["spike_type"] = "normal"
            
            # VALIDATION: Ensure no infinite values
            ts = ts.replace([np.inf, -np.inf], np.nan)
            ts = ts.dropna(subset=["requests", "timestamp"])
            
            if not ts.empty and validate_dataframe(ts, "timeseries", required_columns=["requests", "timestamp"]):
                base = alt.Chart(ts).encode(
                    x=alt.X("timestamp:T", title="Time", axis=alt.Axis(labelAngle=-45))
                )
                line = base.mark_line(color="#1f77b4", strokeWidth=2).encode(
                    y=alt.Y("requests:Q", title="Requests per hour")
                )
                points = base.mark_point(size=80, filled=True).encode(
                    y="requests:Q",
                    color=alt.Color(
                        "spike_type:N",
                        scale=alt.Scale(
                            domain=["error", "volume", "latency", "normal"], 
                            range=["#dc3545", "#ff9800", "#007bff", "#1f77b4"]
                        ),
                        legend=alt.Legend(title="Spike Type")
                    ),
                    tooltip=[
                        alt.Tooltip("timestamp:T", title="Time"),
                        alt.Tooltip("requests:Q", title="Requests"),
                        alt.Tooltip("error_rate:Q", format=".2%", title="Error Rate"),
                        alt.Tooltip("spike_type", title="Type")
                    ]
                )
                chart = (line + points).properties(height=300).interactive()
                render_chart(chart)
            else:
                st.warning("No valid timeseries data to display")
    else:
        st.info("No data in selected view.")

    st.markdown("---")

    # Multi-service Trace Explorer
    st.markdown("## Multi-Service Trace Explorer")
    if traces_df is not None and not traces_df.empty:
        trace_id = st.selectbox("Select Correlation ID", traces_df["correlation_id"].head(100).tolist())
        trace_row = traces_df[traces_df["correlation_id"] == trace_id].iloc[0]
        st.write(f"**Trace Length:** {trace_row['trace_length']} | **Start:** {trace_row['trace_start']} | **End:** {trace_row['trace_end']}")
        st.write(pd.DataFrame({
            "Request ID": trace_row["request_ids"],
            "Service": trace_row["services"]
        }))
    else:
        st.info("No trace data available.")

    st.markdown("---")

    # Session Request Sequence Explorer
    st.markdown("## Session Request Sequence Explorer")
    if session_events_df is not None and not session_events_df.empty:
        sess_id = st.selectbox("Select Session ID", session_events_df["session_id"].head(100).tolist())
        sess_row = session_events_df[session_events_df["session_id"] == sess_id].iloc[0]
        st.write(f"**User:** {sess_row['user_id']} | **Session Length:** {sess_row['session_length']} | **Start:** {sess_row['session_start']} | **End:** {sess_row['session_end']}")
        st.write(pd.DataFrame({
            "Request ID": sess_row["request_sequence"],
            "Endpoint": sess_row["endpoints"],
            "Status": sess_row["statuses"]
        }))
    else:
        st.info("No session event data available.")

    st.markdown("---")

    # Latency distribution
    st.markdown("### Response Time Distribution")
    if total_requests and validate_dataframe(fdf[["latency_ms"]], "latency data", required_columns=["latency_ms"]):
        # Remove any invalid latency values
        latency_valid = fdf[fdf["latency_ms"].notna() & (fdf["latency_ms"] >= 0)].copy()
        
        if not latency_valid.empty:
            hist = alt.Chart(latency_valid).mark_bar(color="#1f77b4", opacity=0.7).encode(
                alt.X("latency_ms:Q", bin=alt.Bin(maxbins=50), title="Response time (ms)"),
                alt.Y("count()", title="Frequency")
            ).properties(height=250)
            render_chart(hist)

            # Latency buckets table
            st.markdown("### Latency Buckets")
            if "latency_bucket" in fdf.columns:
                bucket_counts = fdf["latency_bucket"].value_counts().reindex(["fast", "medium", "slow"]).fillna(0).astype(int)
                bucket_total = bucket_counts.sum()
                if bucket_total > 0:
                    bucket_df = pd.DataFrame({
                        "Latency Bucket": ["Fast (<100ms)", "Medium (100-300ms)", "Slow (>300ms)"],
                        "Count": bucket_counts.values.tolist(),
                        "Percentage": [f"{(c / bucket_total * 100):.1f}%" for c in bucket_counts.values]
                    })
                    st.table(bucket_df)
                else:
                    st.info("No latency bucket data available")
            else:
                st.info("Latency bucket column not found")
        else:
            st.warning("No valid latency data to display")
    else:
        st.info("No latency data.")

    st.markdown("---")

    # Endpoint Health
    st.markdown("## Endpoint Health")
    if total_requests:
        eps = fdf.groupby("endpoint_template").agg(
            requests=("request_id", "count"),
            error_rate=("error_flag", "mean"),
            p95=("latency_ms", lambda x: int(np.percentile(x, 95)) if len(x) else 0),
            p99=("latency_ms", lambda x: int(np.percentile(x, 99)) if len(x) else 0)
        ).reset_index().sort_values("requests", ascending=False)

        if validate_dataframe(eps, "endpoint health", required_columns=["error_rate"]) and len(eps) > 0:
            bar = alt.Chart(eps).mark_bar().encode(
                x=alt.X("error_rate:Q", axis=alt.Axis(format='.0%'), title="Error Rate"),
                y=alt.Y("endpoint_template:N", sort="-x", title=None),
                color=alt.condition(
                    alt.datum.error_rate > 0.05,
                    alt.value("#dc3545"),
                    alt.value("#28a745")
                ),
                tooltip=[
                    alt.Tooltip("endpoint_template", title="Endpoint"),
                    alt.Tooltip("requests", title="Requests"),
                    alt.Tooltip("error_rate:Q", format=".2%", title="Error Rate"),
                    alt.Tooltip("p95", title="P95 (ms)"),
                    alt.Tooltip("p99", title="P99 (ms)")
                ]
            ).properties(height=250)
            render_chart(bar)
            
            # Endpoint stats table
            st.markdown("### Statistics")
            eps_display = eps[["endpoint_template", "requests", "p95", "p99", "error_rate"]].head(8).copy()
            eps_display.columns = ["Endpoint", "Requests", "P95", "P99", "Error Rate"]
            eps_display["Error Rate"] = eps_display["Error Rate"].apply(lambda x: f"{x*100:.2f}%")
            eps_display = eps_display.reset_index(drop=True)
            st.table(eps_display)
        else:
            st.warning("Insufficient endpoint data")
    else:
        st.info("No endpoint stats available.")

    st.markdown("---")

    # Endpoint deep dive
    st.markdown("## Endpoint Deep Dive")

    # Get unique endpoint templates for selection
    templates = sorted(fdf["endpoint_template"].unique()) if total_requests else []

    if templates:
        selected_for_latency = st.selectbox("Select endpoint", options=templates, index=0)
        lat_df = fdf[fdf["endpoint_template"] == selected_for_latency].copy()
        
        if not lat_df.empty and validate_dataframe(lat_df[["latency_ms"]], "endpoint latency", required_columns=["latency_ms"]):
            # Remove invalid latency values
            lat_df = lat_df[lat_df["latency_ms"].notna() & (lat_df["latency_ms"] >= 0)]
            
            if not lat_df.empty:
                hist2 = alt.Chart(lat_df).mark_bar(color="#ff9800", opacity=0.7).encode(
                    alt.X("latency_ms:Q", bin=alt.Bin(maxbins=30), title="Response time (ms)"),
                    alt.Y("count()", title="Count")
                ).properties(height=180)
                render_chart(hist2)
                
                st.markdown("### Slowest Requests")
                slowest = lat_df[["timestamp", "request_id", "status", "latency_ms"]].sort_values("latency_ms", ascending=False).head(10).copy()
                slowest.columns = ["Timestamp", "Request ID", "Status", "Latency"]
                slowest["Timestamp"] = slowest["Timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")
                slowest = slowest.reset_index(drop=True)
                st.table(slowest)
            else:
                st.info("No valid latency data for selected endpoint.")
        else:
            st.info("No data for selected endpoint.")
    else:
        st.info("No endpoints available")

    st.markdown("---")

    # Traffic Analysis & Errors
    st.markdown("## Traffic Analysis & Error Logs")

    if total_requests:
        col1, col2 = st.columns(2)
        
        with col1:
            st.markdown("### By Region")
            if "region" in fdf.columns:
                region_counts = fdf["region"].value_counts().head(10)
                if not region_counts.empty:
                    region_df = pd.DataFrame({
                        "Region": region_counts.index.tolist(),
                        "Requests": region_counts.values.tolist(),
                        "Share": [f"{(c / region_counts.sum() * 100):.1f}%" for c in region_counts.values]
                    })
                    st.table(region_df)
                else:
                    st.info("No region data available")
            else:
                st.info("Region column not found")
        
        with col2:
            st.markdown("### By Device")
            if "client_device" in fdf.columns:
                device_counts = fdf["client_device"].value_counts().head(8)
                if not device_counts.empty:
                    device_df = pd.DataFrame({
                        "Device": device_counts.index.tolist(),
                        "Requests": device_counts.values.tolist(),
                        "Share": [f"{(c / device_counts.sum() * 100):.1f}%" for c in device_counts.values]
                    })
                    st.table(device_df)
                else:
                    st.info("No device data available")
            else:
                st.info("Client device column not found")
        
        # Recent Failures
        st.markdown("### Recent Failures")
        failures = fdf[fdf["status"] >= 400].sort_values("timestamp", ascending=False)
        if not failures.empty:
            failures_display = failures[["timestamp", "endpoint", "status", "error_message", "request_id"]].head(50).copy()
            failures_display.columns = ["Timestamp", "Endpoint", "Status", "Error", "Request ID"]
            failures_display["Timestamp"] = failures_display["Timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")
            failures_display = failures_display.reset_index(drop=True)
            
            st.dataframe(failures_display, width='stretch', height=400)
            
            if st.button("Export Failures"):
                out = os.path.join(DATA_DIR, "failures_export.jsonl")
                failures.to_json(out, orient="records", lines=True, date_format="iso")
                st.success(f"Exported {len(failures)} failures to {out}")
        else:
            st.info("No failures found")
    else:
        st.info("No data available")

    st.markdown("---")

    # Data Export
    st.markdown("## Data Export")
    if st.button("Download Filtered Data"):
        out = os.path.join(DATA_DIR, "filtered_export.jsonl")
        fdf.to_json(out, orient="records", lines=True, date_format="iso")
        st.success(f"Exported {len(fdf)} records to {out}")

    # --- Excel Export Button ---
    st.markdown("## Excel Export")
    # Prepare summary, endpoint_stats, error_log, raw_data
    summary = [
        "Executive Summary",
        f"Total Requests: {total_requests:,}",
        f"Error Rate: {error_rate:.2%}",
        f"Avg Latency: {avg_latency} ms",
        f"P95: {p95} ms, P99: {p99} ms"
    ]
    # Use the same logic as your endpoint stats and failures tables
    endpoint_stats = eps_display if 'eps_display' in locals() else pd.DataFrame()
    error_log = failures_display if 'failures_display' in locals() else pd.DataFrame()
    raw_data = fdf.head(1000)  # Limit for Excel size

    if not endpoint_stats.empty and not error_log.empty and not raw_data.empty:
        excel_bytes = export_to_excel(summary, endpoint_stats, error_log, raw_data)
        st.download_button(
            label="Download Excel Export",
            data=excel_bytes,
            file_name="api_logs_export.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
    else:
        st.info("Not enough data for Excel export.")

    st.markdown("---")
    st.caption("Made by Ramokhele Manyeli © 2025")

def export_to_excel(summary, endpoint_stats, error_log, raw_data):
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "Executive Summary"
    ws2 = wb.create_sheet("Endpoint Statistics")
    ws3 = wb.create_sheet("Error Log Details")
    ws4 = wb.create_sheet("Raw Data")

    # --- Sheet 1: Executive Summary ---
    for i, line in enumerate(summary, 1):
        ws1.cell(row=i, column=1, value=line)
        ws1.cell(row=i, column=1).font = Font(bold=True if i == 1 else False)
    ws1.column_dimensions['A'].width = 60

    # --- Sheet 2: Endpoint Statistics ---
    for r in dataframe_to_rows(endpoint_stats, index=False, header=True):
        ws2.append(r)
    for cell in ws2[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="B7DEE8")
    
    # Safe error rate highlighting
    try:
        error_rate_col_idx = list(endpoint_stats.columns).index("Error Rate") + 1
        for row in ws2.iter_rows(min_row=2, min_col=1, max_col=endpoint_stats.shape[1]):
            error_cell = row[error_rate_col_idx - 1]
            if error_cell.value and isinstance(error_cell.value, str) and '%' in error_cell.value:
                try:
                    error_val = float(error_cell.value.strip('%'))
                    if error_val > 5:
                        for cell in row:
                            cell.fill = PatternFill("solid", fgColor="FFC7CE")
                except (ValueError, AttributeError):
                    pass
    except (ValueError, IndexError):
        log.warning("Could not highlight error rates in Excel export")
    
    thin = Side(border_style="thin", color="000000")
    for row in ws2.iter_rows():
        for cell in row:
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
    
    # Add bar chart for error rates
    try:
        chart = BarChart()
        chart.title = "Endpoint Error Rates"
        chart.y_axis.title = 'Error Rate (%)'
        chart.x_axis.title = 'Endpoint'
        error_rate_col = list(endpoint_stats.columns).index("Error Rate") + 1
        data = Reference(ws2, min_col=error_rate_col, min_row=1, max_row=ws2.max_row)
        cats = Reference(ws2, min_col=1, min_row=2, max_row=ws2.max_row)
        chart.add_data(data, titles_from_data=True)
        chart.set_categories(cats)
        ws2.add_chart(chart, f"E{ws2.max_row+2}")
    except Exception as e:
        log.warning(f"Could not add chart to Excel: {e}")

    # --- Sheet 3: Error Log Details ---
    for r in dataframe_to_rows(error_log, index=False, header=True):
        ws3.append(r)
    for cell in ws3[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="F4B084")
    
    try:
        status_col_idx = list(error_log.columns).index("Status") + 1
        for row in ws3.iter_rows(min_row=2, min_col=1, max_col=error_log.shape[1]):
            row[status_col_idx - 1].font = Font(bold=True, color="FF0000")
    except (ValueError, IndexError):
        log.warning("Could not highlight status codes in Excel export")
    
    for row in ws3.iter_rows():
        for cell in row:
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)

    # --- Sheet 4: Raw Data ---
    for r in dataframe_to_rows(raw_data, index=False, header=True):
        ws4.append(r)
    for cell in ws4[1]:
        cell.font = Font(bold=True)
    for row in ws4.iter_rows():
        for cell in row:
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)

    # Save to BytesIO
    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)
    return bio


# --- Data Quality Report Page ---
def show_data_quality_report(df):
    st.title("Data Quality Report")

    st.header("Data Completeness Metrics")

    # Percentage of null values per field
    null_percent = df.isnull().mean() * 100
    st.subheader("Null Values per Field (%)")
    null_df = pd.DataFrame({
        "Field": null_percent.index,
        "Null %": null_percent.values
    }).sort_values("Null %", ascending=False)
    st.dataframe(null_df, width='stretch')

    # Record count validation (expected vs actual)
    expected_count = 100000  # TODO: Set expected count as needed
    actual_count = len(df)
    st.write(f"Expected records: {expected_count:,}")
    st.write(f"Actual records: {actual_count:,}")

    # Duplicate detection report
    duplicates = df.duplicated().sum()
    st.write(f"Duplicate records: {duplicates:,}")

    st.header("Data Validation Checks")

    # Status codes in valid range (100-599) - Fixed column name
    invalid_status = df[~df['status'].between(100, 599)] if 'status' in df.columns else pd.DataFrame()
    st.write(f"Invalid status codes: {len(invalid_status):,}")

    # Latency values are positive
    invalid_latency = df[df['latency_ms'] < 0] if 'latency_ms' in df.columns else pd.DataFrame()
    st.write(f"Negative latency values: {len(invalid_latency):,}")

    # Timestamps are sequential (assumes logs are sorted by timestamp)
    if 'timestamp' in df.columns:
        try:
            ts_sorted = pd.to_datetime(df['timestamp']).sort_values()
            out_of_order = (ts_sorted.diff().dt.total_seconds() < 0).sum()
        except Exception as e:
            log.warning(f"Could not check timestamp ordering: {e}")
            out_of_order = 0
    else:
        out_of_order = 0
    st.write(f"Out-of-order timestamps: {out_of_order:,}")

    # Required fields are present
    required_fields = ['timestamp', 'endpoint', 'status', 'latency_ms']
    missing_required = df[required_fields].isnull().any(axis=1).sum() if all(f in df.columns for f in required_fields) else 0
    st.write(f"Records missing required fields: {missing_required:,}")

    st.header("Data Health Score")

    # Simple scoring: deduct points for each issue
    score = 100
    score -= null_percent.mean() * 0.5
    score -= (duplicates / actual_count) * 10 if actual_count else 0
    score -= (len(invalid_status) / actual_count) * 20 if actual_count else 0
    score -= (len(invalid_latency) / actual_count) * 10 if actual_count else 0
    score -= (out_of_order / actual_count) * 10 if actual_count else 0
    score -= (missing_required / actual_count) * 20 if actual_count else 0
    score = max(0, min(100, round(score)))
    st.metric("Data Health Score", f"{score}/100")
    st.progress(score / 100)

    st.header("Alerts")
    alerts = []
    if null_percent.max() > 10:
        alerts.append("⚠️ High null percentage in some fields.")
    if duplicates > 0:
        alerts.append("⚠️ Duplicate records detected.")
    if len(invalid_status) > 0:
        alerts.append("⚠️ Invalid status codes present.")
    if len(invalid_latency) > 0:
        alerts.append("⚠️ Negative latency values found.")
    if out_of_order > 0:
        alerts.append("⚠️ Timestamps are not sequential.")
    if missing_required > 0:
        alerts.append("⚠️ Some records missing required fields.")
    
    if not alerts:
        st.success("✅ No major data quality issues detected.")
    else:
        for alert in alerts:
            st.error(alert)
    
    st.markdown("---")
    st.caption("Made by Ramokhele Manyeli © 2025")


def show_exploratory_analysis(df, period_df, anomaly_df, sla_df, traces_df, session_events_df):
    st.title("Exploratory Analysis")
    st.write("Interactive exploratory data analysis for analysts and engineers.")

    # Filters
    min_dt = pd.to_datetime(df["timestamp"]).min()
    max_dt = pd.to_datetime(df["timestamp"]).max()
    if min_dt is None or pd.isna(min_dt):
        st.warning("No timestamp data available for EDA.")
        return
    if min_dt.date() == max_dt.date():
        min_dt = max_dt - timedelta(days=7)

    dr = st.sidebar.date_input(
        "EDA Date Range",
        value=(min_dt.date(), max_dt.date()),
        min_value=min_dt.date(),
        max_value=max_dt.date()
    )

    if isinstance(dr, tuple) and len(dr) == 2:
        start_date, end_date = dr
    else:
        start_date = end_date = dr

    fdf = df[(pd.to_datetime(df["timestamp"]) >= pd.to_datetime(start_date)) & (pd.to_datetime(df["timestamp"]) <= pd.to_datetime(end_date) + pd.Timedelta(days=1))].copy()

    st.markdown("## Overview")
    total_requests = len(fdf)
    error_rate = fdf["error_flag"].mean() if total_requests else 0.0
    avg_latency = fdf["latency_ms"].mean() if total_requests else None
    p95 = int(np.percentile(fdf["latency_ms"].dropna(), 95)) if total_requests and fdf["latency_ms"].dropna().size else None

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Requests", fmt_int_with_commas_or_na(total_requests))
    c2.metric("Error Rate", fmt_pct_or_na(error_rate))
    c3.metric("Avg Latency", fmt_int_ms_or_na(avg_latency))
    c4.metric("P95", fmt_int_ms_or_na(p95))

    st.markdown("---")

    st.markdown("## Time Series: Requests per Hour")
    if total_requests:
        fdf["timestamp"] = pd.to_datetime(fdf["timestamp"], errors='coerce')
        ts = (
            fdf.set_index("timestamp")
            .resample("1H")
            .agg(requests=("request_id", "count"))
            .reset_index()
        )
        ts = ts.replace([np.inf, -np.inf], np.nan).dropna(subset=["requests", "timestamp"])
        if not ts.empty:
            chart = alt.Chart(ts).mark_line(color="#1f77b4").encode(
                x=alt.X("timestamp:T", title="Time"),
                y=alt.Y("requests:Q", title="Requests per hour")
            ).properties(height=300).interactive()
            render_chart(chart)
        else:
            st.info("Insufficient timeseries data for selected window.")
    else:
        st.info("No data for selected window.")

    st.markdown("---")

    st.markdown("## Latency Distribution")
    if total_requests and "latency_ms" in fdf.columns and fdf["latency_ms"].dropna().size:
        lat_valid = fdf[fdf["latency_ms"].notna() & (fdf["latency_ms"] >= 0)].copy()
        if not lat_valid.empty:
            hist = alt.Chart(lat_valid).mark_bar(color="#ff9800").encode(
                alt.X("latency_ms:Q", bin=alt.Bin(maxbins=40), title="Latency (ms)"),
                alt.Y("count()", title="Count")
            ).properties(height=220)
            render_chart(hist)
        else:
            st.info("No valid latency data to render histogram.")
    else:
        st.info("Latency data not available.")

    st.markdown("---")

    st.markdown("## Top Endpoints by Requests")
    if total_requests and "endpoint_template" in fdf.columns:
        top_eps = fdf.groupby("endpoint_template").agg(requests=("request_id", "count"), error_rate=("error_flag", "mean"))
        top_eps = top_eps.sort_values("requests", ascending=False).reset_index().head(20)
        top_eps["error_rate"] = top_eps["error_rate"].apply(lambda x: f"{x:.2%}")
        st.table(top_eps.rename(columns={"endpoint_template": "Endpoint", "requests": "Requests", "error_rate": "Error Rate"}))
    else:
        st.info("No endpoint data available in selected window.")

    st.markdown("---")
    st.caption("Made by Ramokhele Manyeli © 2025")

# --- Page Routing ---
if page == "Executive Summary":
    show_executive_summary(df, period_df, anomaly_df, sla_df)
elif page == "Main Dashboard":
    show_main_dashboard(df, period_df, anomaly_df, sla_df, traces_df, session_events_df)
elif page == "Data Quality Report":
    show_data_quality_report(df)
elif page == "Exploratory Analysis":
    show_exploratory_analysis(df, period_df, anomaly_df, sla_df, traces_df, session_events_df)