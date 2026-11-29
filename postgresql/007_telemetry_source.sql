-- =====================================================================
-- 007_telemetry_source.sql  (idempotent: safe to run again)
-- Missing-telemetry policy (step 3): where the hardware signals of each update came from.
--   'window' = samples inside the training window (normal case)
--   'last'   = no samples in the window; last known values (FL_TELEMETRY_MAX_AGE_S)
--   'none'   = nothing; the formula applied FL_TELEMETRY_MISSING_HW_STRESS
-- Run AFTER 006_device_baseline.sql.
-- =====================================================================

ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS TELEMETRY_SOURCE VARCHAR(20);
