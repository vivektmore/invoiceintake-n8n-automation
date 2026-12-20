#!/bin/sh
# The role the workflows use: read invoices, call the three functions, nothing else.
set -eu
psql -v ON_ERROR_STOP=1 -v pw="$INTAKE_DB_PASSWORD" -U "$POSTGRES_USER" -d "$POSTGRES_DB" <<'SQL'
CREATE ROLE intake LOGIN PASSWORD :'pw';
GRANT SELECT ON invoices TO intake;
GRANT EXECUTE ON FUNCTION claim_emails(jsonb), record_invoice(jsonb),
    decide_invoice(uuid, boolean, text) TO intake;
SQL
