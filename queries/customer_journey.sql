-- User request sequences (customer journey)
-- Business Logic: Shows the ordered sequence of endpoints accessed by each user session.
SELECT user_id, session_id, GROUP_CONCAT(endpoint, ' -> ') AS journey
FROM logs
GROUP BY user_id, session_id;