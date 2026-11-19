-- chg-011 R3 主体网络（ADR-011）：边=有类型、有同意状态、无内容。
CREATE TABLE IF NOT EXISTS subject_edges (
  edge_id TEXT PRIMARY KEY,
  edge_type TEXT NOT NULL CHECK(edge_type IN ('contact','member_of','co_presence')),
  addr_a TEXT NOT NULL,
  addr_b TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('candidate','active','revoked','expired')),
  a_consented INTEGER NOT NULL DEFAULT 0 CHECK(a_consented IN (0,1)),
  b_consented INTEGER NOT NULL DEFAULT 0 CHECK(b_consented IN (0,1)),
  evidence TEXT NOT NULL DEFAULT '{}',
  weight DOUBLE PRECISION NOT NULL DEFAULT 1.0,
  revision INTEGER NOT NULL DEFAULT 1,
  created_at DOUBLE PRECISION NOT NULL,
  updated_at DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_subject_edges_a ON subject_edges(addr_a,edge_type,state);
CREATE INDEX IF NOT EXISTS idx_subject_edges_b ON subject_edges(addr_b,edge_type,state);
