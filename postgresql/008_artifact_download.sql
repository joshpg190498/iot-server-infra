-- =====================================================================
-- 008_artifact_download.sql  (idempotent: safe to run again)
-- OT/IT separation: devices download files only through the artifact gateway.
-- One row per download attempt: audit trail and data for the thesis
-- (bytes, time and integrity per device and object).
-- =====================================================================

CREATE TABLE IF NOT EXISTS ARTIFACT_DOWNLOAD (
    ID               BIGSERIAL PRIMARY KEY,
    DEVICE_LABEL     VARCHAR(255) NOT NULL,   -- device ID (certificate CN, or X-Device-Id with the fleet certificate)
    CERT_CN          VARCHAR(255),            -- CN of the client certificate used
    KIND             VARCHAR(20)  NOT NULL,   -- 'model' or 'dataset'
    OBJECT_KEY       VARCHAR(500) NOT NULL,
    STATUS           VARCHAR(20)  NOT NULL,   -- 'ok', 'denied', 'not_found', 'error'
    HTTP_STATUS      INT,
    BYTES            BIGINT,
    SHA256           VARCHAR(64),             -- computed by the gateway while streaming
    DURATION_MS      BIGINT,
    CLIENT_ADDR      VARCHAR(100),
    DETAIL           VARCHAR(500),
    REQUESTED_AT_UTC TIMESTAMP DEFAULT (NOW() AT TIME ZONE 'UTC')
);

-- Databases that ran an earlier version of this script
ALTER TABLE ARTIFACT_DOWNLOAD ADD COLUMN IF NOT EXISTS CERT_CN VARCHAR(255);

CREATE INDEX IF NOT EXISTS idx_artifact_download_device
    ON ARTIFACT_DOWNLOAD (DEVICE_LABEL, REQUESTED_AT_UTC DESC);
CREATE INDEX IF NOT EXISTS idx_artifact_download_status
    ON ARTIFACT_DOWNLOAD (STATUS, REQUESTED_AT_UTC DESC);
