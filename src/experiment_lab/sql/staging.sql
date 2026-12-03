-- ETL, шаг 1: Raw -> Staging.
-- Скрипт идемпотентен: Staging каждый раз пересобирается целиком.
-- Всё в одной транзакции: при ошибке откатится и очистка, и вставки.

BEGIN;

TRUNCATE TABLE stg_events, stg_assignments, stg_users;

-- 1. Пользователи: чистим email, выбрасываем строки без email и без даты регистрации.
INSERT INTO stg_users (user_id, email, first_name, last_name, country, signup_at)
SELECT user_id,
       lower(trim(email)),
       trim(first_name),
       trim(last_name),
       trim(country),
       signup_at
FROM raw_users
WHERE user_id IS NOT NULL
  AND email IS NOT NULL
  AND trim(email) <> ''
  AND signup_at IS NOT NULL;

-- 2. Назначения: только для известных пользователей и только группы A/B.
INSERT INTO stg_assignments (user_id, group_name, assigned_at)
SELECT a.user_id, a.group_name, a.assigned_at
FROM raw_assignments a
JOIN stg_users u ON u.user_id = a.user_id
WHERE a.group_name IN ('A', 'B')
  AND a.assigned_at IS NOT NULL;

-- 3. События: только для назначенных пользователей, допустимых типов и не раньше назначения.
INSERT INTO stg_events (event_id, user_id, event_type, occurred_at)
SELECT e.event_id, e.user_id, e.event_type, e.occurred_at
FROM raw_events e
JOIN stg_assignments a ON a.user_id = e.user_id
WHERE e.event_type IN ('view', 'add_to_cart', 'purchase')
  AND e.occurred_at >= a.assigned_at;

COMMIT;
