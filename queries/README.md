# SQL Query Library

This folder contains reusable SQL queries for analyzing API log data. Each query answers a specific business question and is documented with detailed comments explaining the business logic.

## Queries

- **top_error_endpoints.sql**: Identifies which API endpoints have the highest number of error responses (HTTP 4xx/5xx).
- **peak_traffic_hours.sql**: Determines the hours of the day with the highest request volume.
- **user_session_analysis.sql**: Calculates the average session length for each user type (e.g., guest, registered).
- **latency_trends.sql**: Shows 7-day trends of average latency by endpoint.
- **regional_performance.sql**: Aggregates average latency and error rate by region.
- **error_rate_by_device.sql**: Analyzes error rates for each device type.
- **slowest_transactions.sql**: Lists the top 100 slowest requests by latency.
- **daily_summary.sql**: Provides daily rollup statistics: request count, average latency, and error rate.
- **correlation_analysis.sql**: Examines correlation of error rates or latency between different services.
- **customer_journey.sql**: Shows the ordered sequence of endpoints accessed by each user session (customer journey).

Each query is self-contained and can be run against the DuckDB database created from the API logs. See comments in each file for details on logic and usage.
