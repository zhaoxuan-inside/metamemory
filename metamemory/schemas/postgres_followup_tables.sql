-- Private references are not authorization; no target FK removes CAS history on profile deletion.
CREATE TABLE IF NOT EXISTS opportunity_followups (
 tenant_id TEXT NOT NULL, domain_id TEXT NOT NULL, owner_actor TEXT NOT NULL,
 profile_id TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('saved','dismissed','cleared')),
 revision INTEGER NOT NULL CHECK(revision>=1), updated_at DOUBLE PRECISION NOT NULL,
 PRIMARY KEY(tenant_id,domain_id,owner_actor,profile_id)
);
CREATE INDEX IF NOT EXISTS idx_followup_owner_state ON opportunity_followups(tenant_id,domain_id,owner_actor,state,profile_id);
