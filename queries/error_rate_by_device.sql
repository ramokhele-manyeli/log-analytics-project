-- Error patterns by device type
-- Business Logic: Shows error rates for each device type.
SELECT device_type, COUNT(*) AS total_requests,
  SUM(CASE WHEN status_code >= 400 THEN 1 ELSE 0 END) AS error_count,
  SUM(CASE WHEN status_code >= 400 THEN 1 ELSE 0 END) * 1.0 / COUNT(*) AS error_rate
FROM logs
GROUP BY device_type
ORDER BY error_rate DESC;