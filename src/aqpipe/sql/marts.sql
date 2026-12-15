-- Marts are rebuilt from staging on every run: they are always consistent with it.

DROP TABLE IF EXISTS mart_daily;
DROP TABLE IF EXISTS mart_exceedances;
DROP TABLE IF EXISTS mart_city_summary;

-- Daily value per city and pollutant, compared with the WHO guideline.
-- PM2.5, PM10, NO2: 24-hour mean. Ozone: daily maximum of the 8-hour rolling mean.
CREATE TABLE mart_daily AS
WITH ozone_8h AS (
    SELECT
        city,
        measured_date,
        AVG(value) OVER (
            PARTITION BY city
            ORDER BY measured_at
            ROWS BETWEEN 7 PRECEDING AND CURRENT ROW
        ) AS rolling_8h
    FROM stg_air_quality
    WHERE pollutant = 'ozone'
),
daily AS (
    SELECT city, measured_date, pollutant, AVG(value) AS daily_value, COUNT(*) AS hours
    FROM stg_air_quality
    WHERE pollutant <> 'ozone'
    GROUP BY city, measured_date, pollutant
    UNION ALL
    SELECT city, measured_date, 'ozone' AS pollutant, MAX(rolling_8h), COUNT(*)
    FROM ozone_8h
    GROUP BY city, measured_date
)
SELECT
    d.city,
    d.measured_date,
    d.pollutant,
    g.label,
    d.daily_value,
    g.guideline,
    CASE WHEN d.daily_value > g.guideline THEN 1 ELSE 0 END AS exceeds,
    d.hours
FROM daily d
JOIN ref_guidelines g ON g.pollutant = d.pollutant;

-- Days above the guideline, per city and pollutant (only complete days count).
CREATE TABLE mart_exceedances AS
SELECT
    city,
    pollutant,
    label,
    SUM(exceeds) AS days_above,
    COUNT(*) AS days,
    AVG(daily_value) AS mean_value,
    MAX(daily_value) AS worst_value
FROM mart_daily
WHERE hours >= 20
GROUP BY city, pollutant, label;

-- One line per city, ranked by fine particle pollution.
CREATE TABLE mart_city_summary AS
SELECT
    city,
    AVG(CASE WHEN pollutant = 'pm2_5' THEN daily_value END) AS mean_pm2_5,
    SUM(exceeds) AS pollutant_days_above,
    RANK() OVER (
        ORDER BY AVG(CASE WHEN pollutant = 'pm2_5' THEN daily_value END) DESC
    ) AS pm2_5_rank
FROM mart_daily
WHERE hours >= 20
GROUP BY city;
