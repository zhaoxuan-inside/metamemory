-- 去重旧检查点及 FTS 记录，保留最后一次写入；不生成业务数据。
DELETE FROM task_steps WHERE id NOT IN (
  SELECT MAX(id) FROM task_steps GROUP BY task_id, node_id, COALESCE(iteration,-1)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_steps_checkpoint ON task_steps(task_id, node_id, COALESCE(iteration,-1));
DELETE FROM fts_docs WHERE rowid NOT IN (SELECT MAX(rowid) FROM fts_docs GROUP BY ns, doc_id);
CREATE INDEX IF NOT EXISTS idx_outbox_task ON outbox_events(json_extract(payload,'$.task_id'), id);
CREATE TABLE IF NOT EXISTS api_rate_limits (
  identity TEXT PRIMARY KEY,
  window_start REAL NOT NULL,
  hits INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rate_expiry ON api_rate_limits(window_start);
