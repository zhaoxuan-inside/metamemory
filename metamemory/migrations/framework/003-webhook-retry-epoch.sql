UPDATE webhook_deliveries SET next_retry_at=unixepoch(CAST(next_retry_at AS TEXT))
WHERE CAST(next_retry_at AS TEXT) LIKE '____-__-__T%';
