-- One row per metric sample collected from cAdvisor.
CREATE TABLE IF NOT EXISTS metrics (
    id              BIGSERIAL PRIMARY KEY,
    ts              TIMESTAMPTZ      NOT NULL DEFAULT now(),
    container_name  TEXT             NOT NULL,
    cpu_percent     DOUBLE PRECISION NOT NULL,
    memory_bytes    BIGINT           NOT NULL,
    memory_mb       DOUBLE PRECISION GENERATED ALWAYS AS (memory_bytes / 1048576.0) STORED
);

CREATE INDEX IF NOT EXISTS idx_metrics_ts ON metrics (ts);
CREATE INDEX IF NOT EXISTS idx_metrics_container_ts ON metrics (container_name, ts);
