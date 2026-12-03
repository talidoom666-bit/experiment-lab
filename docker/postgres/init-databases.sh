#!/usr/bin/env bash
set -Eeuo pipefail

# The official PostgreSQL image runs this only for a new, empty data volume.
# psql quotes identifiers and values; credentials are never printed here.
psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    --set=ON_ERROR_STOP=1 \
    --set=app_user="$APP_DB_USER" \
    --set=app_password="$APP_DB_PASSWORD" \
    --set=app_db="$APP_DB_NAME" \
    --set=airflow_user="$AIRFLOW_DB_USER" \
    --set=airflow_password="$AIRFLOW_DB_PASSWORD" \
    --set=airflow_db="$AIRFLOW_DB_NAME" <<'SQL'
CREATE ROLE :"app_user" LOGIN PASSWORD :'app_password';
CREATE ROLE :"airflow_user" LOGIN PASSWORD :'airflow_password';
CREATE DATABASE :"app_db" OWNER :"app_user";
CREATE DATABASE :"airflow_db" OWNER :"airflow_user";
REVOKE ALL ON DATABASE :"app_db" FROM PUBLIC;
REVOKE ALL ON DATABASE :"airflow_db" FROM PUBLIC;
SQL