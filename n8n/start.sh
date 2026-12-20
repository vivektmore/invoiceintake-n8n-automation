#!/bin/sh
# Loads the credentials and workflows into n8n, then starts it.
set -eu

loaded=/home/node/.n8n/workflows-loaded

# n8n creates its encryption key on its first real start, and nothing can be imported before that.
if [ ! -e "$loaded" ]; then
  env -u INTAKE_DB_PASSWORD -u LLM_API_KEY n8n start &
  until wget -qO /dev/null http://127.0.0.1:5678/healthz/readiness 2>/dev/null; do
    kill -0 $! # stops here if n8n could not start
    sleep 1
  done
  kill $!
  wait $! || true
fi

node -e '
const { INTAKE_DB_PASSWORD, LLM_API_KEY } = process.env;
console.log(JSON.stringify([
  { id: "invoiceDb0000001", name: "Invoice database", type: "postgres", data: {
      host: "db", port: 5432, database: "invoices", user: "intake", password: INTAKE_DB_PASSWORD, ssl: "disable" } },
  { id: "mailServer000001", name: "Mail server", type: "smtp", data: {
      host: "mail", port: 1025, secure: false, disableStartTls: true, user: "", password: "" } },
  { id: "languageModel001", name: "Language model", type: "httpHeaderAuth", data: {
      name: "Authorization", value: `Bearer ${LLM_API_KEY}` } },
]));' > /tmp/credentials.json
n8n import:credentials --input=/tmp/credentials.json
rm /tmp/credentials.json
# Workflows can read the environment, so the secrets go before n8n starts.
unset INTAKE_DB_PASSWORD LLM_API_KEY

# Import only new or changed files: a restart must not undo edits made in the editor.
version=$(cat /setup/workflows/*.json | sha256sum | cut -d" " -f1)
if [ "$(cat "$loaded" 2>/dev/null || true)" != "$version" ]; then
  n8n import:workflow --separate --input=/setup/workflows
  n8n publish:workflow --id=invoiceIntake001
  n8n publish:workflow --id=invoiceReview001
  echo "$version" > "$loaded"
fi

exec n8n start
