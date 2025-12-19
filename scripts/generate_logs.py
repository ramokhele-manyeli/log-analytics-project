import os
import json
import random
import argparse
from datetime import datetime, timedelta
from faker import Faker
import uuid
from collections import defaultdict

fake = Faker()
RANDOM_SEED = 42

# --- Defaults (produces 50k by default; configurable) ---
DEFAULT_NUM_LOGS = 50000
DEFAULT_DAYS = 7
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_FILE = os.path.join(PROJECT_ROOT, "data", "api_logs.jsonl")

# Services, endpoints and weights (can be customized via args)
SERVICES = {
    "api-backend": {
        "endpoints": [("/items", "GET", 40), ("/search", "GET", 35), ("/health", "GET", 5)],
        "response_times": {"/items": (40, 220), "/search": (80, 600), "/health": (5, 40)},
        "status_dist": {200: 95, 400: 2, 500: 3}
    },
    "auth-service": {
        "endpoints": [("/auth/login", "POST", 70), ("/auth/refresh", "POST", 30)],
        "response_times": {"/auth/login": (30, 250), "/auth/refresh": (20, 120)},
        "status_dist": {200: 92, 401: 5, 500: 3}
    },
    "search-service": {
        "endpoints": [("/search", "GET", 80), ("/suggest", "GET", 20)],
        "response_times": {"/search": (60, 500), "/suggest": (20, 120)},
        "status_dist": {200: 94, 408: 3, 500: 3}
    }
}

# Geo / device / user_type weights
GEO_COUNTRIES = [("US", 50), ("DE", 10), ("GB", 8), ("IN", 12), ("BR", 5), ("CN", 5), ("AU", 5), ("RU", 5)]
COUNTRY_TO_REGION = {"US": "NA", "DE": "EU", "GB": "EU", "IN": "APAC", "BR": "LATAM", "CN": "APAC", "AU": "APAC", "RU": "EMEA"}
DEVICE_WEIGHTS = [("desktop", 50), ("mobile", 40), ("tablet", 10)]
USER_TYPES = [("guest", 50), ("registered", 45), ("admin", 5)]

LATENCY_THRESHOLDS = {"fast": 100, "medium": 300}

# Hour weights to simulate peaks (local hours)
HOUR_WEIGHTS = [0.6]*24
for h in (8,9,10,11,17,18,19): HOUR_WEIGHTS[h] = 1.2
for h in (12,13): HOUR_WEIGHTS[h] = 1.4

def pick_weighted(items_weights):
    items, weights = zip(*items_weights)
    return random.choices(items, weights=weights, k=1)[0]

def sample_incident_windows(start, end, max_windows=3, min_length_minutes=30, max_length_hours=6):
    total_seconds = int((end - start).total_seconds())
    windows = []
    for _ in range(random.randint(0, max_windows)):
        if total_seconds <= 3600:
            break
        start_offset = random.randint(0, total_seconds - 3600)
        length = random.randint(min_length_minutes*60, max_length_hours*3600)
        ws = start + timedelta(seconds=start_offset)
        we = ws + timedelta(seconds=length)
        windows.append((ws, min(we, end)))
    return windows

def is_in_windows(ts, windows):
    for ws, we in windows:
        if ws <= ts <= we:
            return True
    return False

def latency_bucket(ms):
    if ms <= LATENCY_THRESHOLDS["fast"]:
        return "fast"
    if ms <= LATENCY_THRESHOLDS["medium"]:
        return "medium"
    return "slow"

def generate_timestamp(start, end):
    day_count = (end.date() - start.date()).days + 1
    day_offset = random.randint(0, max(0, day_count - 1))
    chosen_day = start.date() + timedelta(days=day_offset)
    hour = random.choices(list(range(24)), weights=HOUR_WEIGHTS, k=1)[0]
    minute = random.randint(0,59)
    second = random.randint(0,59)
    ts = datetime.combine(chosen_day, datetime.min.time()) + timedelta(hours=hour, minutes=minute, seconds=second)
    if ts < start: ts = start + timedelta(seconds=random.randint(0,300))
    if ts > end: ts = end - timedelta(seconds=random.randint(0,300))
    return ts

def choose_service_endpoint():
    # Flatten service endpoints according to weights across services
    choices = []
    for service, spec in SERVICES.items():
        for ep, method, w in spec["endpoints"]:
            choices.append((service, ep, method, w))
    services_cols = [ ( (s,ep,m), w ) for s,ep,m,w in choices ]
    items, weights = zip(*services_cols)
    service, endpoint, method = random.choices(items, weights=weights, k=1)[0]
    # For endpoints with {id} pattern create a realistic id sometimes
    if "{id}" in endpoint:
        endpoint_full = endpoint.replace("{id}", str(random.randint(1,200000)))
    else:
        endpoint_full = endpoint
    return service, endpoint_full, endpoint, method

def choose_status_code(service, endpoint_template, ts, incident_windows, base_status=None):
    spec = SERVICES[service]
    base = base_status or spec.get("status_dist", {200:95,500:5})
    dist = dict(base)
    if is_in_windows(ts, incident_windows):
        # Increase 5xx and 429 for incidents
        for k in list(dist.keys()):
            dist[k] = max(1, int(dist[k]*0.6))
        dist[500] = dist.get(500, 0) + 30
        dist[429] = dist.get(429, 0) + 8
        dist[200] = max(1, dist.get(200,1))
    codes, weights = zip(*dist.items())
    return random.choices(codes, weights=weights, k=1)[0]

def generate_response_time(service, endpoint_template, status_code, ts, incident_windows):
    base_min, base_max = SERVICES[service]["response_times"].get(endpoint_template, (40,300))
    # incidents increase latency with high probability
    if is_in_windows(ts, incident_windows) and random.random() < 0.8:
        return random.randint(base_max, base_max * 6)
    # small chance of global spike
    if random.random() < 0.003:
        return random.randint(base_max*3, base_max*12)
    # server errors may be faster or capped
    if status_code >= 500:
        return random.randint(base_min, min(base_max + 200, base_min + 400))
    if random.random() < 0.04:
        return random.randint(base_max, base_max * 3)
    return random.randint(base_min, base_max)

def build_trace_chain(start_ts, length=3):
    # Create correlated requests across services using same correlation_id
    chain = []
    correlation_id = str(uuid.uuid4())
    ts = start_ts
    for _ in range(length):
        # small propagation delay between chained requests
        ts = ts + timedelta(milliseconds=random.randint(20, 2000))
        service, endpoint_full, endpoint_template, method = choose_service_endpoint()
        chain.append((ts, service, endpoint_full, endpoint_template, method, correlation_id))
    return chain

def ensure_output_dir(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)

def main(num_logs=DEFAULT_NUM_LOGS, days=DEFAULT_DAYS, seed=RANDOM_SEED, incidents=3):
    random.seed(seed)
    Faker.seed(seed)
    now = datetime.now()
    start = now - timedelta(days=days)
    end = now

    incident_windows = sample_incident_windows(start, end, max_windows=incidents)
    logs = []
    # Pre-create some users to simulate realistic repeat users
    user_pool = [f"user_{i}" for i in range(1, 2000)]
    session_pool = {}
    correlation_pool = []

    for i in range(num_logs):
        # occasionally inject a short trace chain (correlated calls)
        if random.random() < 0.002:
            chain = build_trace_chain(generate_timestamp(start,end), length=random.randint(2,5))
            for ts, service, endpoint_full, endpoint_template, method, correlation_id in chain:
                status = choose_status_code(service, endpoint_template, ts, incident_windows)
                resp = generate_response_time(service, endpoint_template, status, ts, incident_windows)
                country = pick_weighted(GEO_COUNTRIES)
                region = COUNTRY_TO_REGION.get(country, "OTHER")
                device = pick_weighted(DEVICE_WEIGHTS)
                user_type = pick_weighted(USER_TYPES)
                user_id = None
                if user_type != "guest" and random.random() < 0.8:
                    user_id = random.choice(user_pool)
                sess = session_pool.get(user_id) if user_id and random.random() < 0.7 else f"sess_{uuid.uuid4().hex[:12]}"
                if user_id: session_pool[user_id] = sess
                req = {
                    "timestamp": ts.isoformat(),
                    "ingestion_time": (ts + timedelta(seconds=random.randint(1,300))).isoformat(),
                    "request_id": str(uuid.uuid4()),
                    "service_name": service,
                    "endpoint": endpoint_full,
                    "http_method": method,
                    "endpoint_template": endpoint_template,
                    "status_code": status,
                    "response_time_ms": resp,
                    "log_level": ("INFO" if status < 400 else ("WARN" if status < 500 else "ERROR")),
                    "user_id": user_id,
                    "session_id": sess,
                    "client_ip": fake.ipv4_public(),
                    "client_country": country,
                    "region": region,
                    "client_device": device,
                    "user_type": user_type,
                    "correlation_id": correlation_id,
                }
                if status >= 400:
                    req["error_message"] = f"Simulated error {status}"
                logs.append(req)
            continue

        ts = generate_timestamp(start, end)
        service, endpoint_full, endpoint_template, method = choose_service_endpoint()
        status = choose_status_code(service, endpoint_template, ts, incident_windows)
        resp = generate_response_time(service, endpoint_template, status, ts, incident_windows)
        country = pick_weighted(GEO_COUNTRIES)
        region = COUNTRY_TO_REGION.get(country, "OTHER")
        device = pick_weighted(DEVICE_WEIGHTS)
        user_type = pick_weighted(USER_TYPES)
        user_id = None
        if user_type != "guest" and random.random() < 0.65:
            user_id = random.choice(user_pool)
        session_id = session_pool.get(user_id) if user_id and random.random() < 0.7 else (f"sess_{uuid.uuid4().hex[:12]}" if random.random() < 0.6 else None)
        if user_id and session_id:
            session_pool[user_id] = session_id

        correlation_id = None
        # sometimes tag requests with correlation ids (distributed traces)
        if random.random() < 0.01:
            correlation_id = str(uuid.uuid4())

        entry = {
            "timestamp": ts.isoformat(),
            "ingestion_time": (ts + timedelta(seconds=random.randint(1,600))).isoformat(),
            "request_id": str(uuid.uuid4()),
            "service_name": service,
            "endpoint": endpoint_full,
            "http_method": method,
            "endpoint_template": endpoint_template,
            "status_code": status,
            "response_time_ms": resp,
            "log_level": ("INFO" if status < 400 else ("WARN" if status < 500 else "ERROR")),
            "user_id": user_id,
            "session_id": session_id,
            "client_ip": fake.ipv4_public(),
            "client_country": country,
            "region": region,
            "client_device": device,
            "user_type": user_type,
            "correlation_id": correlation_id,
        }
        if status >= 400:
            entry["error_message"] = f"Simulated error {status}"
        logs.append(entry)

    # Chronological ordering
    logs.sort(key=lambda x: x["timestamp"])

    # Post-process derived analytics fields: hour_of_day, error_flag, latency_bucket, is_peak_hour, cumulative_user_requests
    user_counts = defaultdict(int)
    peak_hours = {h for h,w in enumerate(HOUR_WEIGHTS) if w >= 1.2}
    for rec in logs:
        ts = datetime.fromisoformat(rec["timestamp"])
        rec["hour_of_day"] = ts.hour
        rec["error_flag"] = rec.get("status_code",0) >= 400
        rec["latency_bucket"] = latency_bucket(rec.get("response_time_ms",0))
        rec["is_peak_hour"] = rec["hour_of_day"] in peak_hours
        uid = rec.get("user_id")
        if uid:
            user_counts[uid] += 1
            rec["cumulative_user_requests"] = user_counts[uid]
        else:
            rec["cumulative_user_requests"] = 0

    # Write JSONL
    ensure_output_dir(OUTPUT_FILE)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        for rec in logs:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print(f"Wrote {len(logs)} logs to {OUTPUT_FILE}")
    print(f"Incidents windows: {len(incident_windows)}")
    for idx, w in enumerate(incident_windows, 1):
        print(f"  Incident {idx}: {w[0].isoformat()} -> {w[1].isoformat()}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate synthetic API logs (JSONL) for analytics/testing.")
    parser.add_argument("--num", "-n", type=int, default=DEFAULT_NUM_LOGS, help="Number of log lines (50k-100k recommended)")
    parser.add_argument("--days", "-d", type=int, default=DEFAULT_DAYS, help="Span in days for timestamps (multi-day traffic)")
    parser.add_argument("--seed", type=int, default=RANDOM_SEED, help="Random seed for reproducibility")
    parser.add_argument("--incidents", "-i", type=int, default=3, help="Max incident windows to simulate")
    args = parser.parse_args()
    main(num_logs=args.num, days=args.days, seed=args.seed, incidents=args.incidents)