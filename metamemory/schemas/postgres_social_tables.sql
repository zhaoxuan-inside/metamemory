-- Contact state is separate from memory associations and content visibility.
CREATE TABLE IF NOT EXISTS social_relationships (
    relationship_id TEXT PRIMARY KEY,
    party_a TEXT NOT NULL,
    party_b TEXT NOT NULL,
    inviter TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('pending','accepted','revoked')),
    version INTEGER NOT NULL DEFAULT 1,
    created_at DOUBLE PRECISION NOT NULL,
    updated_at DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_social_a ON social_relationships(party_a,relationship_id);
CREATE INDEX IF NOT EXISTS idx_social_b ON social_relationships(party_b,relationship_id);
CREATE TABLE IF NOT EXISTS social_authorizations (
    relationship_id TEXT NOT NULL REFERENCES social_relationships(relationship_id),
    entry_id TEXT NOT NULL REFERENCES memory_entries(entry_id) ON DELETE CASCADE,
    purpose TEXT NOT NULL,
    issuer TEXT NOT NULL,
    recipient_domain TEXT NOT NULL,
    auth_id TEXT NOT NULL REFERENCES authorization_records(auth_id) ON DELETE CASCADE,
    PRIMARY KEY(relationship_id,entry_id,purpose)
);
