CREATE TABLE IF NOT EXISTS entry_annotations (
  entry_id TEXT PRIMARY KEY REFERENCES memory_entries(entry_id) ON DELETE CASCADE,
  method TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memory_terms (
  entry_id TEXT NOT NULL REFERENCES memory_entries(entry_id) ON DELETE CASCADE,
  tenant_id TEXT NOT NULL,
  term TEXT NOT NULL,
  weight DOUBLE PRECISION NOT NULL,
  PRIMARY KEY(entry_id, term)
);
CREATE INDEX IF NOT EXISTS idx_terms_tenant ON memory_terms(tenant_id, term, entry_id);
