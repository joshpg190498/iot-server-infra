-- =====================================================================
-- 006_device_baseline.sql  (idempotent: safe to run again)
-- Formula v3: separate the capacity of a device from its state.
--   - DEVICES.HW_CLASS: hardware class, selects the thermal range of the formula
--       'pi4' (70-85 °C), 'pi3b' (70-85 °C), 'pi3bplus' (55-75 °C; soft limit at 60 °C)
--   - DEVICE_BASELINE: normal training speed and PSI of each device and model,
--       measured in the calibration rounds of a run (neutral weights, no stress).
--   - UPDATES_FL: expected steps (from the baseline) and calibration flag.
-- Run AFTER 004_fl_rounds.sql.
-- =====================================================================

ALTER TABLE DEVICES ADD COLUMN IF NOT EXISTS HW_CLASS VARCHAR(30);

CREATE TABLE IF NOT EXISTS DEVICE_BASELINE (
    ID              SERIAL PRIMARY KEY,
    ID_DEVICE       VARCHAR(255) REFERENCES DEVICES(ID_DEVICE) ON DELETE CASCADE,
    MODEL_NAME      VARCHAR(100) NOT NULL,
    RUN_ID          VARCHAR(100),
    STEPS_PER_SEC   DOUBLE PRECISION NOT NULL,   -- r_k0: normal training speed
    CPU_PSI         DOUBLE PRECISION,            -- normal CPU pressure while training (%)
    MEM_PSI         DOUBLE PRECISION,            -- normal memory pressure while training (%)
    TEMP_MAX        DOUBLE PRECISION,            -- max temperature during calibration (°C)
    ROUNDS          INT NOT NULL,                -- calibration rounds used (median)
    MEASURED_AT_UTC TIMESTAMP DEFAULT (NOW() AT TIME ZONE 'UTC')
);
CREATE INDEX IF NOT EXISTS idx_device_baseline_last
    ON DEVICE_BASELINE (ID_DEVICE, MODEL_NAME, MEASURED_AT_UTC DESC);

ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS EXPECTED_STEPS DOUBLE PRECISION;
ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS CALIBRATION BOOLEAN DEFAULT FALSE;

-- Hardware class of the current testbed (edit for new devices)
UPDATE DEVICES SET HW_CLASS = 'pi4'      WHERE ID_DEVICE = 'NODE001'    AND HW_CLASS IS NULL;
UPDATE DEVICES SET HW_CLASS = 'pi3bplus' WHERE ID_DEVICE = 'NODE003'    AND HW_CLASS IS NULL;
UPDATE DEVICES SET HW_CLASS = 'pi3b'     WHERE ID_DEVICE = 'VPNNODE001' AND HW_CLASS IS NULL;
