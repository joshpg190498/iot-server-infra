-- =====================================================================
-- 011_campaign_data.sql  (idempotent: safe to run again)
-- Step A3: data of each run (served datasets from Kaggle, Dirichlet partition per
-- seed) and the leave-one-out quality measured on the server validation set.
-- Run AFTER 010_campaign_tracking.sql.
-- =====================================================================

ALTER TABLE RUN_FL ADD COLUMN IF NOT EXISTS DIRICHLET_ALPHA  DOUBLE PRECISION; -- 0 = IID
ALTER TABLE RUN_FL ADD COLUMN IF NOT EXISTS DATASET_VERSION  VARCHAR(30);
ALTER TABLE RUN_FL ADD COLUMN IF NOT EXISTS DATASET_SOURCE   JSONB;    -- Kaggle handle, files sha256, split

-- Per round: global model on the validation set and cost of the leave-one-out
ALTER TABLE ROUND_FL ADD COLUMN IF NOT EXISTS VAL_LOSS     DOUBLE PRECISION;
ALTER TABLE ROUND_FL ADD COLUMN IF NOT EXISTS VAL_ACCURACY DOUBLE PRECISION;
ALTER TABLE ROUND_FL ADD COLUMN IF NOT EXISTS LOO_MS       DOUBLE PRECISION;  -- analysis only, not H5
