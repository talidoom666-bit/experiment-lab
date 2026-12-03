-- ETL, шаг 2: Staging -> Mart.
-- Накопительная конверсия: в каждый день считаем всех, кто купил к этому дню включительно.
-- Знаменатель постоянный (все назначенные в группе), поэтому CR монотонно растёт.

BEGIN;

TRUNCATE TABLE mart_experiment_daily;

INSERT INTO mart_experiment_daily (experiment_day, group_name, users_total, users_converted, conversion_rate)
WITH days AS (
    SELECT generate_series(
               (SELECT min((assigned_at AT TIME ZONE 'UTC')::date) FROM stg_assignments),
               (SELECT max((occurred_at AT TIME ZONE 'UTC')::date) FROM stg_events),
               INTERVAL '1 day'
           )::date AS experiment_day
),
group_sizes AS (
    SELECT group_name, count(*)::integer AS users_total
    FROM stg_assignments
    GROUP BY group_name
),
first_purchase AS (
    SELECT a.group_name,
           e.user_id,
           min((e.occurred_at AT TIME ZONE 'UTC')::date) AS purchase_day
    FROM stg_events e
    JOIN stg_assignments a ON a.user_id = e.user_id
    WHERE e.event_type = 'purchase'
    GROUP BY a.group_name, e.user_id
)
SELECT d.experiment_day,
       g.group_name,
       g.users_total,
       count(fp.user_id)::integer AS users_converted,
       round(count(fp.user_id)::numeric / g.users_total, 6) AS conversion_rate
FROM days d
CROSS JOIN group_sizes g
LEFT JOIN first_purchase fp
       ON fp.group_name = g.group_name
      AND fp.purchase_day <= d.experiment_day
GROUP BY d.experiment_day, g.group_name, g.users_total;

COMMIT;
