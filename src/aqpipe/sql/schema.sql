-- Staging layer: one row per city, hour and pollutant (long format).
-- Timestamps are ISO 8601 strings in UTC, which sort correctly on both engines.
CREATE TABLE IF NOT EXISTS stg_air_quality (
    city          TEXT NOT NULL,
    measured_at   TEXT NOT NULL,
    measured_date TEXT NOT NULL,
    pollutant     TEXT NOT NULL,
    value         DOUBLE PRECISION NOT NULL,
    source_file   TEXT NOT NULL,
    PRIMARY KEY (city, measured_at, pollutant)
);

-- Lineage: which raw file was loaded, when, and how many rows it produced.
CREATE TABLE IF NOT EXISTS load_log (
    source_file TEXT NOT NULL,
    city        TEXT NOT NULL,
    loaded_at   TEXT NOT NULL,
    rows_loaded INTEGER NOT NULL,
    rows_skipped INTEGER NOT NULL
);

-- Reference data: WHO 2021 guidelines, in µg/m³.
CREATE TABLE IF NOT EXISTS ref_guidelines (
    pollutant TEXT PRIMARY KEY,
    label     TEXT NOT NULL,
    guideline DOUBLE PRECISION NOT NULL
);
