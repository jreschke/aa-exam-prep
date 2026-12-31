-- T008: SourceResource - ingested resources with license gating (Constitution VII)
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE source_resource (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            TEXT NOT NULL,
    resource_type   TEXT NOT NULL CHECK (resource_type IN ('slide_deck', 'study_guide', 'primekg')),
    license_status  TEXT NOT NULL DEFAULT 'unresolved'
                        CHECK (license_status IN ('unresolved', 'cleared', 'excluded')),
    ingestion_version INTEGER NOT NULL DEFAULT 1,
    is_active       BOOLEAN NOT NULL DEFAULT false,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- A resource cannot be marked active for ingestion while license status is unresolved (FR-018)
CREATE OR REPLACE FUNCTION enforce_license_gate() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.is_active = true AND NEW.license_status <> 'cleared' THEN
        RAISE EXCEPTION 'source_resource % cannot be activated: license_status is %, not cleared',
            NEW.id, NEW.license_status;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_license_gate
    BEFORE INSERT OR UPDATE ON source_resource
    FOR EACH ROW EXECUTE FUNCTION enforce_license_gate();
