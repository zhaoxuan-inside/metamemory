-- chg-014 运维数据面（ADR-012）：跨 cell 指标与状态聚合。cell 推送→本表→/v1/ops 只读面。
CREATE TABLE IF NOT EXISTS cell_status (
  cell_id TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT '',
  reported_at DOUBLE PRECISION NOT NULL,
  tenants INTEGER NOT NULL DEFAULT 0,
  episodes INTEGER NOT NULL DEFAULT 0,
  entries INTEGER NOT NULL DEFAULT 0,
  storage_bytes INTEGER NOT NULL DEFAULT 0,
  workers_alive INTEGER NOT NULL DEFAULT 0,
  detail TEXT NOT NULL DEFAULT '{}',
  PRIMARY KEY (cell_id, role)
);
CREATE TABLE IF NOT EXISTS cell_metrics (
  cell_id TEXT NOT NULL,
  reported_at DOUBLE PRECISION NOT NULL,
  name TEXT NOT NULL,
  value DOUBLE PRECISION NOT NULL,
  PRIMARY KEY (cell_id, reported_at, name)
);
CREATE INDEX IF NOT EXISTS idx_cell_metrics_name ON cell_metrics (name, reported_at);
