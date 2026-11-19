-- chg-011 R1 组织租户（ADR-010）：组织=多成员的租户（A5），不动 auth schema、不建 accounts 行。
CREATE TABLE IF NOT EXISTS orgs (
  tenant_id TEXT PRIMARY KEY,
  org_domain TEXT NOT NULL,
  org_actor TEXT NOT NULL,
  name TEXT NOT NULL,
  name_canonical TEXT NOT NULL UNIQUE,
  verification_state TEXT NOT NULL DEFAULT 'unverified'
    CHECK(verification_state IN ('unverified','pending','verified','rejected')),
  revision INTEGER NOT NULL DEFAULT 1,
  created_by TEXT NOT NULL,
  created_at DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS org_members (
  tenant_id TEXT NOT NULL,
  personal_tenant_id TEXT NOT NULL,
  personal_domain_id TEXT NOT NULL,
  personal_actor TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('owner','admin','member')),
  state TEXT NOT NULL CHECK(state IN ('pending','accepted','declined','left','removed')),
  revision INTEGER NOT NULL DEFAULT 1,
  invited_by TEXT NOT NULL,
  invited_at DOUBLE PRECISION NOT NULL,
  closed_at DOUBLE PRECISION,
  PRIMARY KEY (tenant_id, personal_actor)
);
CREATE INDEX IF NOT EXISTS idx_org_members_personal ON org_members(personal_tenant_id,personal_actor,state);
CREATE TABLE IF NOT EXISTS org_verifications (
  verification_id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  method TEXT NOT NULL CHECK(method IN ('manual')),
  material_refs TEXT NOT NULL DEFAULT '[]',
  applicant TEXT NOT NULL,
  reviewer TEXT,
  state TEXT NOT NULL CHECK(state IN ('pending','verified','rejected')),
  note TEXT,
  submitted_at DOUBLE PRECISION NOT NULL,
  decided_at DOUBLE PRECISION,
  expires_at DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS idx_org_verifications_tenant ON org_verifications(tenant_id,state);
