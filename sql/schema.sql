-- ============================ RAW ============================
-- Слой Raw хранит данные так, как их отдал источник.
-- Только первичные ключи и NOT NULL на ключевых полях:
-- внешние ключи и проверки качества выполняются в Staging.

CREATE TABLE IF NOT EXISTS raw_users (
    user_id     BIGINT PRIMARY KEY,
    email       TEXT,
    first_name  TEXT,
    last_name   TEXT,
    country     TEXT,
    signup_at   TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS raw_assignments (
    user_id      BIGINT      PRIMARY KEY,
    group_name   TEXT        NOT NULL,
    assigned_at  TIMESTAMPTZ NOT NULL,
    CONSTRAINT raw_assignments_group_name_check
        CHECK (group_name IN ('A', 'B'))
);

CREATE TABLE IF NOT EXISTS raw_events (
    event_id     BIGINT      PRIMARY KEY,
    user_id      BIGINT      NOT NULL,
    event_type   TEXT        NOT NULL,
    occurred_at  TIMESTAMPTZ NOT NULL,
    CONSTRAINT raw_events_event_type_check
        CHECK (event_type IN ('view', 'add_to_cart', 'purchase'))
);
-- =========================== STAGING ===========================
-- Очищенные данные, полностью пересобираются из Raw при каждом запуске.
-- Здесь появляются внешние ключи: битые связи не попадут в аналитику.

CREATE TABLE IF NOT EXISTS stg_users (
    user_id     BIGINT PRIMARY KEY,
    email       TEXT,
    first_name  TEXT,
    last_name   TEXT,
    country     TEXT,
    signup_at   TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS stg_assignments (
    user_id      BIGINT      PRIMARY KEY
                 REFERENCES stg_users (user_id),
    group_name   TEXT        NOT NULL,
    assigned_at  TIMESTAMPTZ NOT NULL,
    CONSTRAINT stg_assignments_group_name_check
        CHECK (group_name IN ('A', 'B'))
);

CREATE TABLE IF NOT EXISTS stg_events (
    event_id     BIGINT      PRIMARY KEY,
    user_id      BIGINT      NOT NULL
                 REFERENCES stg_assignments (user_id),
    event_type   TEXT        NOT NULL,
    occurred_at  TIMESTAMPTZ NOT NULL,
    CONSTRAINT stg_events_event_type_check
        CHECK (event_type IN ('view', 'add_to_cart', 'purchase'))
);

-- Индекс только для FK: PostgreSQL не индексирует ссылающиеся колонки сам.
CREATE INDEX IF NOT EXISTS idx_stg_events_user_id ON stg_events (user_id);

-- ============================ MART ============================
-- Накопительная конверсия по дням и группам: данные для графика.
-- users_total — ВСЕ назначенные пользователи группы (постоянный знаменатель),
-- users_converted — уникальные пользователи с покупкой по этот день включительно.

CREATE TABLE IF NOT EXISTS mart_experiment_daily (
    experiment_day   DATE    NOT NULL,
    group_name       TEXT    NOT NULL,
    users_total      INTEGER NOT NULL,
    users_converted  INTEGER NOT NULL,
    conversion_rate  NUMERIC(10, 6) NOT NULL,
    CONSTRAINT mart_experiment_daily_pkey
        PRIMARY KEY (experiment_day, group_name),
    CONSTRAINT mart_experiment_daily_group_name_check
        CHECK (group_name IN ('A', 'B')),
    CONSTRAINT mart_experiment_daily_users_total_check
        CHECK (users_total > 0),
    CONSTRAINT mart_experiment_daily_users_converted_check
        CHECK (users_converted BETWEEN 0 AND users_total),
    CONSTRAINT mart_experiment_daily_conversion_rate_check
        CHECK (conversion_rate BETWEEN 0 AND 1)
);

-- ========================= РЕЗУЛЬТАТЫ =========================
-- Журнал расчётов: каждое нажатие «Пересчитать» добавляет строку.

CREATE TABLE IF NOT EXISTS experiment_results (
    result_id        BIGSERIAL   PRIMARY KEY,
    calculated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    experiment_name  TEXT        NOT NULL,
    users_a          INTEGER     NOT NULL,
    users_b          INTEGER     NOT NULL,
    conversions_a    INTEGER     NOT NULL,
    conversions_b    INTEGER     NOT NULL,
    cr_a             NUMERIC(10, 6) NOT NULL,
    cr_b             NUMERIC(10, 6) NOT NULL,
    absolute_diff    NUMERIC(10, 6) NOT NULL,
    relative_uplift  NUMERIC(12, 6),
    z_statistic      DOUBLE PRECISION NOT NULL,
    p_value          DOUBLE PRECISION NOT NULL,
    ci_lower         NUMERIC(10, 6) NOT NULL,
    ci_upper         NUMERIC(10, 6) NOT NULL,
    ci_method        TEXT        NOT NULL DEFAULT 'newcomb',
    alpha            NUMERIC(4, 3) NOT NULL DEFAULT 0.05,
    srm_p_value      DOUBLE PRECISION NOT NULL,
    srm_passed       BOOLEAN     NOT NULL,
    CONSTRAINT experiment_results_users_a_check      CHECK (users_a > 0),
    CONSTRAINT experiment_results_users_b_check      CHECK (users_b > 0),
    CONSTRAINT experiment_results_conversions_a_check CHECK (conversions_a BETWEEN 0 AND users_a),
    CONSTRAINT experiment_results_conversions_b_check CHECK (conversions_b BETWEEN 0 AND users_b),
    CONSTRAINT experiment_results_cr_a_check         CHECK (cr_a BETWEEN 0 AND 1),
    CONSTRAINT experiment_results_cr_b_check         CHECK (cr_b BETWEEN 0 AND 1),
    CONSTRAINT experiment_results_absolute_diff_check CHECK (absolute_diff BETWEEN -1 AND 1),
    CONSTRAINT experiment_results_p_value_check      CHECK (p_value BETWEEN 0 AND 1),
    CONSTRAINT experiment_results_ci_check           CHECK (ci_lower <= ci_upper
                                                        AND ci_lower >= -1 AND ci_upper <= 1),
    CONSTRAINT experiment_results_alpha_check        CHECK (alpha BETWEEN 0 AND 1),
    CONSTRAINT experiment_results_srm_p_value_check  CHECK (srm_p_value BETWEEN 0 AND 1)
);

-- Последний результат
CREATE INDEX IF NOT EXISTS idx_experiment_results_calculated_at
    ON experiment_results (calculated_at DESC);
