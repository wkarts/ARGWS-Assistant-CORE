#!/usr/bin/env bash
set -euo pipefail
export CORE_MODE=demo
printf -v CORE_DEMO_OPERATOR_TOKEN '%064d' 0; CORE_DEMO_OPERATOR_TOKEN=${CORE_DEMO_OPERATOR_TOKEN//0/a}
printf -v CORE_DEMO_REVIEWER_TOKEN '%064d' 0; CORE_DEMO_REVIEWER_TOKEN=${CORE_DEMO_REVIEWER_TOKEN//0/b}
printf -v CORE_DEMO_OTHER_TENANT_TOKEN '%064d' 0; CORE_DEMO_OTHER_TENANT_TOKEN=${CORE_DEMO_OTHER_TENANT_TOKEN//0/c}
export CORE_DEMO_OPERATOR_TOKEN CORE_DEMO_REVIEWER_TOKEN CORE_DEMO_OTHER_TENANT_TOKEN
python -m uvicorn core.main:app --host 127.0.0.1 --port 48160 --no-access-log &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
for ((n=0;n<30;n++)); do
  curl -fsS http://127.0.0.1:48160/health/live >/dev/null 2>&1 && break
  sleep 0.2
done
kill -0 "$pid"
node scripts/browser.mjs
node scripts/operator-browser.mjs

node scripts/live-chat-browser.mjs

node scripts/settings-browser.mjs

node scripts/realtime-controls-browser.mjs

node scripts/results-browser.mjs
