-- =====================================================================
-- 010_campaign_tracking.sql  (idempotent: safe to run again)
-- Experiment campaign tracking (step 5 / A2). Everything the thesis needs to
-- plot and test H1-H5 is stored here (and mirrored in MLflow).
--   RUN_FL        one row per training run: design factors, effective config,
--                 versions, outcome (final accuracy, rounds/time to target)
--   STRESS_EVENT  ground truth of the induced stress (filled by the stress injector)
--   ROUND_FL      + timings (H5 overhead), participation, central train metrics
--   UPDATES_FL    + update quality, what the client really used, client timings
-- Run AFTER 009_device_enrollment.sql.
-- =====================================================================

CREATE TABLE IF NOT EXISTS RUN_FL (
    ID                   BIGSERIAL PRIMARY KEY,
    RUN_ID               VARCHAR(100) NOT NULL UNIQUE,   -- same value as ROUND_FL.RUN_ID
    MLFLOW_RUN_ID        VARCHAR(64),
    CAMPAIGN             VARCHAR(100),
    BLOCK                VARCHAR(50),
    STRATEGY             VARCHAR(50) NOT NULL,
    VARIANT              VARCHAR(30),
    SEED                 INT,
    STRESS_PROFILE       VARCHAR(30),
    MODEL_NAME           VARCHAR(100),
    DATASET              VARCHAR(100),
    DATA_SOURCE          VARCHAR(20),
    FEDSBC_ENV           VARCHAR(10),
    NUM_ROUNDS           INT,
    GAMMA                DOUBLE PRECISION,
    LAMBDA               DOUBLE PRECISION,
    ALPHA_WORK           DOUBLE PRECISION,
    PROXIMAL_MU          DOUBLE PRECISION,
    LOCAL_MOMENTUM       DOUBLE PRECISION,
    LOCAL_TIME_BUDGET_S  DOUBLE PRECISION,
    CALIBRATION_ROUNDS   INT,
    TARGET_ACCURACY      DOUBLE PRECISION,
    CONFIG               JSONB,          -- full effective configuration (value and origin)
    NODES                JSONB,          -- device -> partition, hardware class, ...
    VERSIONS             JSONB,          -- python, flwr, tensorflow, numpy
    GIT_COMMIT           VARCHAR(64),
    STATUS               VARCHAR(20) DEFAULT 'running',   -- running | completed | failed
    STARTED_AT_UTC       TIMESTAMP DEFAULT (NOW() AT TIME ZONE 'UTC'),
    ENDED_AT_UTC         TIMESTAMP,
    DURATION_S           DOUBLE PRECISION,
    ROUNDS_COMPLETED     INT,
    FINAL_ACCURACY       DOUBLE PRECISION,   -- mean test accuracy of the last 3 rounds
    BEST_ACCURACY        DOUBLE PRECISION,
    ROUNDS_TO_TARGET     INT,                -- first round with test accuracy >= target
    SECONDS_TO_TARGET    DOUBLE PRECISION,   -- wall clock from run start to that round
    ID_MODEL_VERSION     INT REFERENCES MODEL_VERSION(ID),
    NOTES                TEXT
);
CREATE INDEX IF NOT EXISTS idx_run_fl_campaign ON RUN_FL (CAMPAIGN, BLOCK, STRATEGY, SEED);

CREATE TABLE IF NOT EXISTS STRESS_EVENT (
    ID              BIGSERIAL PRIMARY KEY,
    RUN_ID          VARCHAR(100),
    ROUND_NUMBER    INT,
    DEVICE_LABEL    VARCHAR(255) NOT NULL,
    PROFILE         VARCHAR(30)  NOT NULL,   -- intermittent | persistent | ...
    PARAMS          JSONB,                   -- stress-ng arguments
    STARTED_AT_UTC  TIMESTAMP NOT NULL,
    ENDED_AT_UTC    TIMESTAMP,
    OK              BOOLEAN DEFAULT TRUE,
    DETAIL          VARCHAR(500)
);
CREATE INDEX IF NOT EXISTS idx_stress_event_run ON STRESS_EVENT (RUN_ID, ROUND_NUMBER);
CREATE INDEX IF NOT EXISTS idx_stress_event_device ON STRESS_EVENT (DEVICE_LABEL, STARTED_AT_UTC);

-- Per round: timings for the overhead analysis (H5) and participation
ALTER TABLE ROUND_FL ADD COLUMN IF NOT EXISTS CALIBRATION         BOOLEAN;
ALTER TABLE ROUND_FL ADD COLUMN IF NOT EXISTS PARTICIPANTS        INT;
ALTER TABLE ROUND_FL ADD COLUMN IF NOT EXISTS FAILURES            INT;
ALTER TABLE ROUND_FL ADD COLUMN IF NOT EXISTS TRAIN_PHASE_S       DOUBLE PRECISION; -- send -> all replies
ALTER TABLE ROUND_FL ADD COLUMN IF NOT EXISTS TELEMETRY_GRACE_S   DOUBLE PRECISION; -- configured wait
ALTER TABLE ROUND_FL ADD COLUMN IF NOT EXISTS TELEMETRY_QUERY_MS  DOUBLE PRECISION; -- reading telemetry
ALTER TABLE ROUND_FL ADD COLUMN IF NOT EXISTS HEALTH_MS           DOUBLE PRECISION; -- health formula
ALTER TABLE ROUND_FL ADD COLUMN IF NOT EXISTS AGGREGATION_MS      DOUBLE PRECISION; -- averaging arrays
ALTER TABLE ROUND_FL ADD COLUMN IF NOT EXISTS EVALUATION_S        DOUBLE PRECISION; -- central evaluation
ALTER TABLE ROUND_FL ADD COLUMN IF NOT EXISTS ROUND_DURATION_S    DOUBLE PRECISION; -- send -> evaluated
ALTER TABLE ROUND_FL ADD COLUMN IF NOT EXISTS CENTRAL_TRAIN_ACCURACY DOUBLE PRECISION;
ALTER TABLE ROUND_FL ADD COLUMN IF NOT EXISTS CENTRAL_TRAIN_LOSS  DOUBLE PRECISION;
ALTER TABLE ROUND_FL ADD COLUMN IF NOT EXISTS GENERALIZATION_GAP  DOUBLE PRECISION; -- train acc - test acc
ALTER TABLE ROUND_FL ADD COLUMN IF NOT EXISTS REACHED_TARGET      BOOLEAN;

-- Per node and round: update quality, what the client used, client timings
ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS UPDATE_NORM        DOUBLE PRECISION; -- ||w_k - w_global||
ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS COSINE_TO_AGG      DOUBLE PRECISION; -- cos(update_k, aggregated update)
ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS LOO_DELTA_LOSS     DOUBLE PRECISION; -- leave-one-out (A3)
ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS LOO_DELTA_ACC      DOUBLE PRECISION; -- leave-one-out (A3)
ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS PARTITION_ID       INT;
ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS LABEL_ENTROPY      DOUBLE PRECISION; -- normalized 0..1
ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS CLASS_COUNTS       JSONB;
ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS MOMENTUM_USED      DOUBLE PRECISION;
ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS PROXIMAL_MU_USED   DOUBLE PRECISION;
ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS TIME_BUDGET_S_USED DOUBLE PRECISION;
ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS CLIENT_RECEIVED_UTC TIMESTAMP;      -- message arrived
ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS CLIENT_SETUP_S     DOUBLE PRECISION; -- received -> training starts
ALTER TABLE UPDATES_FL ADD COLUMN IF NOT EXISTS STRESS_PROFILE     VARCHAR(30);      -- stress active in this round
