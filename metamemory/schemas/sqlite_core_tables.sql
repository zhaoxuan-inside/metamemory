-- MetaMemory SQLite 档 schema·核心层（lite 档真源，ADR-002 框架/核心表分离迁移）。
-- 与 PG DDL（core_tables.sql）表名与语义对齐（类型映射同上）。
-- 由 metamemory.domain.persist.PersistentMemoryStore 装载（幂等）。

-- ===== 核心层 =====

CREATE TABLE IF NOT EXISTS memory_episodes (
  episode_id   TEXT PRIMARY KEY,
  tenant_id    TEXT NOT NULL,
  domain_id    TEXT NOT NULL,
  source_uri   TEXT NOT NULL,
  content       TEXT,                      -- 明文保留仅作查询便利；真源为 content_encrypted
  actor         TEXT NOT NULL,
  occurred_at   TEXT NOT NULL,
  topics        TEXT NOT NULL DEFAULT '[]',
  content_hash  TEXT NOT NULL,
  content_encrypted BLOB,                 -- 原文层敏感字段 AES-256-GCM（tenant DEK，_04 安全基线）
  content_key_version INTEGER NOT NULL DEFAULT 1,
  created_at    TEXT NOT NULL,
  UNIQUE (tenant_id, source_uri)
);
CREATE INDEX IF NOT EXISTS idx_episodes_hash ON memory_episodes (content_hash);

CREATE TABLE IF NOT EXISTS segments (
  segment_id    TEXT PRIMARY KEY,
  episode_id    TEXT NOT NULL REFERENCES memory_episodes(episode_id) ON DELETE CASCADE,
  text          TEXT NOT NULL,
  span_start    INTEGER NOT NULL,
  span_end      INTEGER NOT NULL,
  basis         TEXT NOT NULL,
  param_version TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_segments_episode ON segments (episode_id);

CREATE TABLE IF NOT EXISTS memory_entries (
  entry_id         TEXT PRIMARY KEY,
  tenant_id        TEXT NOT NULL,
  domain_id        TEXT NOT NULL,
  subject          TEXT NOT NULL DEFAULT '',
  predicate        TEXT NOT NULL DEFAULT '',
  object_value     TEXT NOT NULL,
  entry_type       TEXT NOT NULL CHECK (entry_type IN ('preference','fact','promise','event','intent','pattern')),
  valid_from       TEXT NOT NULL,
  valid_to         TEXT,
  learned_at       REAL NOT NULL,
  supersedes       TEXT REFERENCES memory_entries(entry_id),
  anchor_episode   TEXT,                        -- 无引文不记忆；唯一例外 entry_type='intent'（声明即来源）
  anchor_start     INTEGER NOT NULL DEFAULT 0,
  anchor_end       INTEGER NOT NULL DEFAULT 0,
  source_level     TEXT NOT NULL CHECK (source_level IN ('S1','S2','S3','S4')),
  confidence       REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  visibility       TEXT NOT NULL CHECK (visibility IN ('L1','L2','L3','L3D','L4','L5')),
  strength         REAL NOT NULL DEFAULT 1.0,
  last_recall_at   REAL,
  embedding        BLOB,
  embedding_model  TEXT,
  injected_suspect INTEGER NOT NULL DEFAULT 0,
  gray_forgotten   INTEGER NOT NULL DEFAULT 0,   -- 灰色遗忘降权（manage.forget gray，可恢复）
  stale            INTEGER NOT NULL DEFAULT 0,   -- 血缘回溯标记（recompute 管道消费）
  conflict_pending INTEGER NOT NULL DEFAULT 0,   -- 真矛盾挂起（GOV-4230：不参与 L4/简报/撮合）
  entity_id        TEXT,                         -- 实体统一（resolve_entities 归一落点）
  created_at       TEXT NOT NULL,
  CHECK (entry_type = 'intent' OR anchor_episode IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS conflict_queue (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id    TEXT NOT NULL,
  src_entry    TEXT NOT NULL,                    -- 新入原子（被挂起方）
  dst_entry    TEXT NOT NULL,                    -- 在位原子（矛盾对方）
  detected_rule TEXT,                            -- 判定依据（NLI judge）
  verdict      TEXT,
  status       TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','resolved','discarded')),
  created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_entries_superseded ON memory_entries (supersedes) WHERE supersedes IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_entries_visibility ON memory_entries (tenant_id, visibility);
CREATE INDEX IF NOT EXISTS idx_entries_active ON memory_entries (tenant_id, subject, predicate) WHERE valid_to IS NULL;

CREATE TABLE IF NOT EXISTS association_edges (
  edge_id     TEXT PRIMARY KEY,
  tenant_id   TEXT NOT NULL,
  edge_type   TEXT NOT NULL CHECK (edge_type IN
    ('entity','temporal','contextual','supersedes','semantic','causal','derived','conflict')),
  src_id      TEXT NOT NULL,
  dst_id      TEXT NOT NULL,
  weight      REAL NOT NULL DEFAULT 1.0,
  confidence  REAL NOT NULL DEFAULT 1.0,
  evidence    TEXT NOT NULL,               -- 无依据不建边
  valid_from  TEXT NOT NULL,
  valid_to    TEXT,
  created_at  TEXT NOT NULL,
  UNIQUE (src_id, dst_id, edge_type)
);
CREATE INDEX IF NOT EXISTS idx_edges_src ON association_edges (src_id, edge_type);
CREATE INDEX IF NOT EXISTS idx_edges_dst ON association_edges (dst_id);

CREATE TABLE IF NOT EXISTS intent_details (
  entry_id          TEXT PRIMARY KEY REFERENCES memory_entries(entry_id) ON DELETE CASCADE,
  state             TEXT NOT NULL DEFAULT 'candidate'
                    CHECK (state IN ('candidate','active','expired','completed')),
  ttl_expires_at    TEXT,
  visibility        TEXT NOT NULL DEFAULT 'L1' CHECK (visibility IN ('L1','L2','L3','L3D','L4','L5')),
  expected_response TEXT NOT NULL DEFAULT 'solution',
  origin            TEXT NOT NULL CHECK (origin IN ('declared','agent_candidate')),
  created_at        TEXT NOT NULL,
  updated_at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_intents_state ON intent_details (state, ttl_expires_at);

CREATE TABLE IF NOT EXISTS published_items (
  item_id           TEXT PRIMARY KEY,
  entry_id          TEXT NOT NULL REFERENCES memory_entries(entry_id) ON DELETE CASCADE,
  level             TEXT NOT NULL CHECK (level IN ('L4','L5')),
  allowed_purposes  TEXT NOT NULL DEFAULT '[]',
  review_status     TEXT NOT NULL DEFAULT 'draft' CHECK (review_status IN ('draft','published','withdrawn')),
  summary           TEXT NOT NULL DEFAULT '',
  published_at      REAL,
  withdraw_deadline REAL                        -- 72h 无痕撤回窗（§11.1-②）
);
CREATE INDEX IF NOT EXISTS idx_published_status ON published_items (review_status, level);

CREATE TABLE IF NOT EXISTS authorization_records (
  auth_id         TEXT PRIMARY KEY,
  tenant_id       TEXT NOT NULL DEFAULT '',
  domain_id       TEXT NOT NULL DEFAULT '',
  grantee         TEXT NOT NULL,
  object_ref      TEXT NOT NULL,               -- 条目/主题域/时间窗
  level           TEXT NOT NULL CHECK (level IN ('L1','L2','L3','L3D','L4','L5')),
  purpose         TEXT NOT NULL,
  allowed_purposes TEXT NOT NULL DEFAULT '[]', -- 允许目的集：公开面裁决谓词（约束 16）
  expires_at      REAL,
  status          TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','revoked','expired')),
  created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_authz_grantee ON authorization_records (grantee, status);

CREATE TABLE IF NOT EXISTS entities (
  id             TEXT PRIMARY KEY,
  tenant_id      TEXT NOT NULL,
  canonical_name TEXT NOT NULL,
  entity_type    TEXT,
  mention_count  INTEGER NOT NULL DEFAULT 0,
  created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_entities_name ON entities (tenant_id, canonical_name);

CREATE TABLE IF NOT EXISTS entity_aliases (
  entity_id TEXT NOT NULL REFERENCES entities(id),
  alias     TEXT NOT NULL,
  PRIMARY KEY (entity_id, alias)
);

CREATE TABLE IF NOT EXISTS vision_rules (
  id         TEXT PRIMARY KEY,
  domain_id  TEXT NOT NULL,
  action     TEXT NOT NULL CHECK (action IN ('deny')),
  rule       TEXT NOT NULL,                 -- json-logic 规则即数据（$.candidate.* / $.querier.*）
  enabled    INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS visibility_events (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  entry_id    TEXT,
  domain_id   TEXT NOT NULL,
  from_level  TEXT,
  to_level    TEXT NOT NULL,
  confirm_ref TEXT,
  created_at  TEXT NOT NULL
);

-- 归属/层追踪（基底数据面：摄取与 persist 逐条目写入；profile 列语义归 layering 包，ADR-007 R2）
CREATE TABLE IF NOT EXISTS episode_access (
    episode_id TEXT PRIMARY KEY REFERENCES memory_episodes(episode_id) ON DELETE CASCADE,
    owner_actor TEXT NOT NULL,
    memory_layer TEXT NOT NULL CHECK(memory_layer IN ('sensitive','factual','profile')),
    revision INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS memory_access (
    entry_id TEXT PRIMARY KEY REFERENCES memory_entries(entry_id) ON DELETE CASCADE,
    owner_actor TEXT NOT NULL,
    memory_layer TEXT NOT NULL CHECK(memory_layer IN ('sensitive','factual','profile')),
    revision INTEGER NOT NULL DEFAULT 1,
    profile_audience TEXT NOT NULL DEFAULT 'contacts' CHECK(profile_audience IN ('public','contacts')),
    profile_state TEXT NOT NULL DEFAULT 'draft' CHECK(profile_state IN ('draft','published','withdrawn','stale'))
);
CREATE INDEX IF NOT EXISTS idx_memory_access_owner ON memory_access(owner_actor,memory_layer,entry_id);
CREATE TABLE IF NOT EXISTS episode_chunks (
  episode_id TEXT NOT NULL REFERENCES memory_episodes(episode_id) ON DELETE CASCADE,
  chunk_index INTEGER NOT NULL,
  chunk_hash TEXT NOT NULL,
  byte_size INTEGER NOT NULL CHECK(byte_size > 0),
  PRIMARY KEY(episode_id, chunk_index)
);
CREATE TABLE IF NOT EXISTS episode_lsh (
  episode_id TEXT NOT NULL REFERENCES memory_episodes(episode_id) ON DELETE CASCADE,
  tenant_id TEXT NOT NULL,
  band_index INTEGER NOT NULL,
  band_value INTEGER NOT NULL,
  simhash TEXT NOT NULL,
  PRIMARY KEY(episode_id, band_index)
);
CREATE INDEX IF NOT EXISTS idx_episode_lsh_band ON episode_lsh(tenant_id,band_index,band_value);
CREATE TABLE IF NOT EXISTS entity_links (
  link_id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  other_entity_id TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('merged','distinct','undone')),
  basis TEXT NOT NULL,
  evidence TEXT NOT NULL DEFAULT '{}',
  revision INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_entity_links_entity ON entity_links(tenant_id,entity_id,status);

CREATE TABLE IF NOT EXISTS episode_signatures (
  episode_id TEXT PRIMARY KEY REFERENCES memory_episodes(episode_id) ON DELETE CASCADE,
  tenant_id TEXT NOT NULL,
  signature TEXT NOT NULL,
  public_key TEXT NOT NULL,
  signed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS drift_curve (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id TEXT NOT NULL,
  snapshot_at REAL NOT NULL,
  embedding_distance REAL NOT NULL,
  entry_count_delta INTEGER NOT NULL DEFAULT 0,
  alert INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_drift_curve ON drift_curve(tenant_id, snapshot_at);

CREATE TABLE IF NOT EXISTS episode_delegation (
  episode_id TEXT PRIMARY KEY REFERENCES memory_episodes(episode_id) ON DELETE CASCADE,
  delegated INTEGER NOT NULL DEFAULT 0 CHECK(delegated IN (0,1))
);
