-- chg-012 R3 主题卷（business/04 L3）：聚类原子→演化摘要卷；卷带锚点引用、可重算、stale 级联。
CREATE TABLE IF NOT EXISTS theme_volumes (
  theme_id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  domain_id TEXT NOT NULL,
  owner_actor TEXT NOT NULL,
  title TEXT NOT NULL,
  digest_text TEXT NOT NULL DEFAULT '',
  member_entry_ids TEXT NOT NULL DEFAULT '[]',
  drift_score DOUBLE PRECISION NOT NULL DEFAULT 0,
  revision INTEGER NOT NULL DEFAULT 1,
  stale INTEGER NOT NULL DEFAULT 0 CHECK(stale IN (0,1)),
  created_at DOUBLE PRECISION NOT NULL,
  updated_at DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_theme_volumes_owner ON theme_volumes(tenant_id,domain_id,owner_actor,stale);
