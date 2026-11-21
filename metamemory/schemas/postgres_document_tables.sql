-- chg-015 组织文档层：文档=组织记忆的一等容器；条目锚定坐标升级为（doc, version, section, span）。
CREATE TABLE IF NOT EXISTS documents (
  doc_id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  domain_id TEXT NOT NULL,
  owner_actor TEXT NOT NULL,
  title TEXT NOT NULL,
  doc_type TEXT NOT NULL DEFAULT 'general',
  version INTEGER NOT NULL DEFAULT 1,
  version_of TEXT,                          -- 版本链根（首版 NULL；后续版指向根 doc_id）
  classification TEXT NOT NULL DEFAULT 'internal'
    CHECK(classification IN ('internal','confidential','public')),
  source_uri TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  effective_at TEXT,
  expires_at TEXT,
  revision INTEGER NOT NULL DEFAULT 1,
  created_at DOUBLE PRECISION NOT NULL,
  UNIQUE(tenant_id, source_uri)
);
CREATE TABLE IF NOT EXISTS document_sections (
  section_id TEXT PRIMARY KEY,
  doc_id TEXT NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
  section_path TEXT NOT NULL,               -- 如 "1/2"（两级标题路径）
  title TEXT NOT NULL DEFAULT '',
  episode_id TEXT NOT NULL REFERENCES memory_episodes(episode_id) ON DELETE CASCADE,
  seq INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_document_sections_doc ON document_sections(doc_id, seq);
CREATE INDEX IF NOT EXISTS idx_documents_version_of ON documents(tenant_id, version_of);
CREATE TABLE IF NOT EXISTS document_meta (
  doc_id TEXT PRIMARY KEY REFERENCES documents(doc_id) ON DELETE CASCADE,
  digest TEXT NOT NULL DEFAULT '',
  blocks TEXT NOT NULL DEFAULT '[]'
);
