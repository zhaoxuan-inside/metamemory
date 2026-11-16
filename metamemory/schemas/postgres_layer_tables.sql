-- Classification is separate from visibility. Missing rows are not inferred or migrated.
CREATE TABLE IF NOT EXISTS credential_owners (
    credential_id TEXT PRIMARY KEY REFERENCES api_keys(key_hash) ON DELETE CASCADE,
    owner_actor TEXT NOT NULL,
    principal_kind TEXT NOT NULL CHECK(principal_kind IN ('human','agent'))
);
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
CREATE TABLE IF NOT EXISTS sensitive_permissions (
    authorization_id TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL REFERENCES memory_entries(entry_id) ON DELETE CASCADE,
    credential_id TEXT NOT NULL REFERENCES api_keys(key_hash) ON DELETE CASCADE,
    owner_actor TEXT NOT NULL,
    purpose TEXT NOT NULL,
    record_revision INTEGER NOT NULL,
    expires_at DOUBLE PRECISION NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('active','revoked'))
);
CREATE INDEX IF NOT EXISTS idx_sensitive_permission_lookup ON sensitive_permissions(entry_id,credential_id,purpose);
CREATE TABLE IF NOT EXISTS profile_sources (
    profile_id TEXT NOT NULL REFERENCES memory_entries(entry_id) ON DELETE CASCADE,
    source_id TEXT NOT NULL,
    source_revision INTEGER NOT NULL,
    PRIMARY KEY(profile_id,source_id)
);
