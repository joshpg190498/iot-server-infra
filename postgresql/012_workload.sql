-- =====================================================================
-- 012_workload.sql  (idempotent: safe to run again)
-- Step A4: main workload of the devices (inference service, modules/inference of
-- iot-device-background). Its state is the ground truth of the experiments: when a
-- device had a demand peak and how much CPU it really used. It is NEVER an input
-- of the health formula; it is only used to check what the telemetry detects.
-- Run AFTER 011_campaign_data.sql.
-- =====================================================================

CREATE TABLE IF NOT EXISTS WORKLOAD (
    ID SERIAL PRIMARY KEY,
    ID_DEVICE VARCHAR(255) REFERENCES DEVICES(ID_DEVICE),
    PROFILE VARCHAR(20),                 -- cycle | steps | fixed | off
    PHASE VARCHAR(20),                   -- base | peak | step | fixed | idle | off
    TARGET_PCT DECIMAL(6, 2),            -- demand asked, % of the whole device CPU
    CPU_PCT DECIMAL(6, 2),               -- CPU really used by the service, same unit
    IPS DECIMAL(12, 1),                  -- inferences per second
    LATENCY_P95_MS DECIMAL(10, 3),       -- p95 time of one batch call
    BATCH INT,
    MEM_MB DECIMAL(8, 1),
    MODEL VARCHAR(100),                  -- bootstrap | <id_model>/v<version>
    COLLECTED_AT_UTC TIMESTAMP,
    INSERTED_AT_UTC TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (ID_DEVICE, COLLECTED_AT_UTC)
);
CREATE INDEX IF NOT EXISTS idx_workload_window ON WORKLOAD (ID_DEVICE, COLLECTED_AT_UTC);

INSERT INTO PARAMETERS (ID_PARAMETER, DEFAULT_PERIOD, TABLE_POINTER, DESCRIPTION, HAS_THRESHOLD, DEFAULT_THRESHOLD_VALUE) VALUES
('workload', 5, 'WORKLOAD', 'Carga del servicio de inferencia (verdad de referencia)', FALSE, NULL)
ON CONFLICT (ID_PARAMETER) DO NOTHING;

-- Reading setting for every device, INACTIVE: it is turned on only on the devices
-- that run the inference service (see scripts/activar_workload.sql).
INSERT INTO DEVICE_READING_SETTINGS (ID_DEVICE, PARAMETER, PERIOD, ACTIVE)
SELECT d.ID_DEVICE, 'workload', 5, FALSE
FROM DEVICES d
ON CONFLICT (ID_DEVICE, PARAMETER) DO NOTHING;

-- Per update: workload of the device during its training window (from WORKLOAD)
ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS WORKLOAD_TARGET_PCT DOUBLE PRECISION;
ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS WORKLOAD_CPU_PCT    DOUBLE PRECISION;
ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS WORKLOAD_PEAK_FRAC  DOUBLE PRECISION; -- 0..1 of the window in a peak
-- STRESS_PROFILE (010) now holds the label: none | base | mixed | peak
