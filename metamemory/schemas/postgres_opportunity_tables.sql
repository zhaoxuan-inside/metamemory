-- Opportunity consent is separate from ordinary profile publication and is never backfilled.
CREATE TABLE IF NOT EXISTS opportunity_listings (
 profile_id TEXT PRIMARY KEY REFERENCES memory_entries(entry_id) ON DELETE CASCADE,
 tenant_id TEXT NOT NULL, domain_id TEXT NOT NULL, owner_actor TEXT NOT NULL,
 kind TEXT CHECK(kind IS NULL OR kind IN ('offer','need')),
 enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)),
 revision INTEGER NOT NULL CHECK(revision>=1), profile_revision INTEGER,
 expires_at DOUBLE PRECISION, updated_at DOUBLE PRECISION NOT NULL,
 CHECK(enabled=0 OR (kind IS NOT NULL AND kind IN ('offer','need') AND profile_revision IS NOT NULL AND expires_at IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS idx_opportunity_active ON opportunity_listings(enabled,kind,expires_at,profile_id);
