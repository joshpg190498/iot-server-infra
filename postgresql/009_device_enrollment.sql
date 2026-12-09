-- =====================================================================
-- 009_device_enrollment.sql  (idempotent: safe to run again)
-- Automatic device enrollment (fleet provisioning):
--   - DEVICES.ENROLLMENT_OPEN: the device may get a new certificate with the
--     shared claim certificate. TRUE for new devices; the gateway sets it to
--     FALSE after issuing. Set it to TRUE again to reinstall a device.
--   - DEVICE_CERT: every certificate issued to a device.
-- Run AFTER 008_artifact_download.sql.
-- =====================================================================

ALTER TABLE DEVICES ADD COLUMN IF NOT EXISTS ENROLLMENT_OPEN BOOLEAN DEFAULT TRUE;

CREATE TABLE IF NOT EXISTS DEVICE_CERT (
    ID                 BIGSERIAL PRIMARY KEY,
    ID_DEVICE          VARCHAR(255) NOT NULL REFERENCES DEVICES(ID_DEVICE) ON DELETE CASCADE,
    SERIAL             VARCHAR(64)  NOT NULL,
    FINGERPRINT_SHA256 VARCHAR(64)  NOT NULL,
    NOT_AFTER_UTC      TIMESTAMP    NOT NULL,
    CLIENT_ADDR        VARCHAR(100),
    ISSUED_AT_UTC      TIMESTAMP DEFAULT (NOW() AT TIME ZONE 'UTC'),
    REVOKED            BOOLEAN DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS idx_device_cert_device ON DEVICE_CERT (ID_DEVICE, ISSUED_AT_UTC DESC);

-- To reinstall a device (it will enroll again on its next install):
--   UPDATE DEVICES SET ENROLLMENT_OPEN = TRUE WHERE ID_DEVICE = 'NODE001';
