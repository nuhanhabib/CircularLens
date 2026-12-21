#!/bin/sh
# Runs once, as the Postgres superuser, when the local database volume is first created.
#
# Two roles keep the running API on least privilege:
#   owner role - owns the schema and runs migrations (DDL).
#   app role   - used by the API at runtime: read and write rows, nothing else.
set -eu

psql -v ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v owner_password="$DB_OWNER_PASSWORD" \
  -v app_password="$DB_APP_PASSWORD" \
  -v db_name="$POSTGRES_DB" <<'SQL'
CREATE ROLE circularlens_owner LOGIN PASSWORD :'owner_password';
CREATE ROLE circularlens_app LOGIN PASSWORD :'app_password';

ALTER DATABASE :"db_name" OWNER TO circularlens_owner;
REVOKE ALL ON DATABASE :"db_name" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db_name" TO circularlens_app;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO circularlens_owner;
GRANT USAGE ON SCHEMA public TO circularlens_app;

-- Extensions need superuser rights locally; the migration's CREATE EXTENSION is then a no-op.
CREATE EXTENSION IF NOT EXISTS vector;

-- Tables and sequences created later by the owner (via migrations) are usable by the app.
ALTER DEFAULT PRIVILEGES FOR ROLE circularlens_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO circularlens_app;
ALTER DEFAULT PRIVILEGES FOR ROLE circularlens_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO circularlens_app;
SQL
