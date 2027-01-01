-- =====================================================================
-- 013_model_registry.sql  (idempotent: safe to run again)
-- Step B1: model registry in S3 with a life cycle and a model card.
--
-- MODEL_VERSION.PATH_TFLITE / PATH_KERAS / PATH_CARD are object keys in the models
-- bucket (S3_BUCKET_MODELS): <model>/<version>/model.tflite|model.keras|model.json.
-- The artifact gateway serves PATH_TFLITE to a device with the version assigned in
-- DEVICE_MODEL (no change there).
--
-- Life cycle: candidate -> approved -> published -> archived (at most one published
-- version per model); every change is kept in MODEL_VERSION_EVENT.
-- Versions registered before B1 were stored on the local disk of the server: they
-- are marked STORAGE = 'local' and archived (they are not in S3).
-- =====================================================================

ALTER TABLE MODEL_VERSION ADD COLUMN IF NOT EXISTS STATUS                VARCHAR(20) NOT NULL DEFAULT 'candidate';
ALTER TABLE MODEL_VERSION ADD COLUMN IF NOT EXISTS STATUS_REASON         TEXT;
ALTER TABLE MODEL_VERSION ADD COLUMN IF NOT EXISTS STATUS_CHANGED_AT_UTC TIMESTAMP;
ALTER TABLE MODEL_VERSION ADD COLUMN IF NOT EXISTS STORAGE               VARCHAR(10) NOT NULL DEFAULT 's3';
ALTER TABLE MODEL_VERSION ADD COLUMN IF NOT EXISTS PATH_CARD             VARCHAR(500);
ALTER TABLE MODEL_VERSION ADD COLUMN IF NOT EXISTS CARD                  JSONB;      -- model card (immutable)
ALTER TABLE MODEL_VERSION ADD COLUMN IF NOT EXISTS SIZE_BYTES            BIGINT;     -- size of the .tflite
ALTER TABLE MODEL_VERSION ADD COLUMN IF NOT EXISTS RUN_ID                VARCHAR(100);  -- RUN_FL.RUN_ID
ALTER TABLE MODEL_VERSION ADD COLUMN IF NOT EXISTS MLFLOW_RUN_ID         VARCHAR(64);

-- Versions of the first registry (local disk, no model card)
UPDATE MODEL_VERSION
   SET STORAGE = 'local', STATUS = 'archived',
       STATUS_REASON = 'registrada en disco local antes de B1 (no está en S3)',
       STATUS_CHANGED_AT_UTC = (NOW() AT TIME ZONE 'UTC')
 WHERE PATH_CARD IS NULL AND STORAGE = 's3' AND STATUS = 'candidate';

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_model_version_status') THEN
        ALTER TABLE MODEL_VERSION ADD CONSTRAINT ck_model_version_status
            CHECK (STATUS IN ('candidate', 'approved', 'published', 'archived'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_model_version_storage') THEN
        ALTER TABLE MODEL_VERSION ADD CONSTRAINT ck_model_version_storage
            CHECK (STORAGE IN ('s3', 'local'));
    END IF;
END $$;

-- At most one published version per model
CREATE UNIQUE INDEX IF NOT EXISTS ux_model_version_published
    ON MODEL_VERSION (ID_MODEL) WHERE STATUS = 'published';
CREATE INDEX IF NOT EXISTS idx_model_version_status ON MODEL_VERSION (STATUS);
CREATE INDEX IF NOT EXISTS idx_model_version_run ON MODEL_VERSION (RUN_ID);

-- History of the life cycle (who, when, why)
CREATE TABLE IF NOT EXISTS MODEL_VERSION_EVENT (
    ID               SERIAL PRIMARY KEY,
    ID_MODEL_VERSION INT NOT NULL REFERENCES MODEL_VERSION(ID) ON DELETE CASCADE,
    FROM_STATUS      VARCHAR(20),
    TO_STATUS        VARCHAR(20) NOT NULL,
    REASON           TEXT,
    ACTOR            VARCHAR(100),            -- fl-server | cli | web user
    AT_UTC           TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC')
);
CREATE INDEX IF NOT EXISTS idx_model_version_event_version ON MODEL_VERSION_EVENT (ID_MODEL_VERSION, AT_UTC);
