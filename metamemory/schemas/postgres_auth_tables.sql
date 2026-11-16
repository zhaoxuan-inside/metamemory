CREATE TABLE IF NOT EXISTS accounts (
 account_id TEXT PRIMARY KEY, username_canonical TEXT NOT NULL UNIQUE, username_display TEXT NOT NULL,
 tenant_id TEXT NOT NULL UNIQUE, domain_id TEXT NOT NULL, owner_actor TEXT NOT NULL,
 password_scheme TEXT NOT NULL, password_salt TEXT NOT NULL, password_hash TEXT NOT NULL, kdf_params TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','disabled')),
 password_version INTEGER NOT NULL DEFAULT 1, created_at DOUBLE PRECISION NOT NULL,
 UNIQUE(tenant_id,domain_id,owner_actor)
);
CREATE TABLE IF NOT EXISTS credential_types (
 credential_id TEXT PRIMARY KEY REFERENCES api_keys(key_hash) ON DELETE CASCADE,
 kind TEXT NOT NULL CHECK(kind IN ('api','browser','task'))
);
CREATE TABLE IF NOT EXISTS browser_sessions (
 credential_id TEXT PRIMARY KEY REFERENCES api_keys(key_hash) ON DELETE CASCADE,
 account_id TEXT NOT NULL REFERENCES accounts(account_id), csrf_token TEXT NOT NULL,
 created_at DOUBLE PRECISION NOT NULL, last_seen_at DOUBLE PRECISION NOT NULL, idle_expires_at DOUBLE PRECISION NOT NULL,
 absolute_expires_at DOUBLE PRECISION NOT NULL, password_version INTEGER NOT NULL, revoked_at DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS idx_browser_account ON browser_sessions(account_id,revoked_at);
CREATE TABLE IF NOT EXISTS auth_challenges (
 cookie_hash TEXT PRIMARY KEY, csrf_hash TEXT NOT NULL, remote_hash TEXT NOT NULL,
 expires_at DOUBLE PRECISION NOT NULL, used INTEGER NOT NULL DEFAULT 0 CHECK(used IN (0,1))
);
CREATE TABLE IF NOT EXISTS auth_rate_buckets (
 bucket_key TEXT PRIMARY KEY, window_start DOUBLE PRECISION NOT NULL, hits INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_kdf_slots (
 slot_id INTEGER PRIMARY KEY, lease_owner TEXT, expires_at DOUBLE PRECISION,
 configured_parallelism INTEGER NOT NULL, configured_lease_seconds INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS platform_operators (
 credential_id TEXT PRIMARY KEY REFERENCES api_keys(key_hash) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS task_authorizations (
 receipt_id TEXT PRIMARY KEY, task_id TEXT NOT NULL UNIQUE REFERENCES tasks(id),
 credential_id TEXT NOT NULL UNIQUE REFERENCES api_keys(key_hash), origin_credential_id TEXT,
 origin_kind TEXT NOT NULL, tenant_id TEXT NOT NULL, domain_id TEXT NOT NULL, owner_actor TEXT NOT NULL,
 principal_kind TEXT NOT NULL, source_id TEXT NOT NULL, source_revision INTEGER NOT NULL,
 source_digest TEXT NOT NULL, params_digest TEXT NOT NULL, config_digest TEXT NOT NULL,
 pipeline_name TEXT NOT NULL, pipeline_version INTEGER NOT NULL, pipeline_digest TEXT NOT NULL,
 actions TEXT NOT NULL, password_version INTEGER, account_id TEXT REFERENCES accounts(account_id),
 expires_at DOUBLE PRECISION NOT NULL, status TEXT NOT NULL CHECK(status IN ('active','revoked'))
);
CREATE INDEX IF NOT EXISTS idx_task_authorization_origin ON task_authorizations(origin_credential_id,status);
