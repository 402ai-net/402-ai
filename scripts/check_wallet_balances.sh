#!/usr/bin/env bash
set -euo pipefail

if ! command -v ssh >/dev/null 2>&1; then
  echo "ssh is required" >&2
  exit 1
fi

if ! command -v jq >/dev/null 2>&1; then
  echo "jq is required" >&2
  exit 1
fi

fetch_host_balances() {
  local host="$1"
  ssh "$host" 'bash -se' <<'EOF'
set -euo pipefail

if [[ "$HOSTNAME" == *lion* ]]; then
  APP_DIR="/root/alittlebitofmoney"
else
  APP_DIR="/home/abm/402ai"
fi

set -a
if [[ -f "$APP_DIR/.env" ]]; then
  # shellcheck disable=SC1090
  source "$APP_DIR/.env"
fi
if [[ -f "$APP_DIR/.env.secrets" ]]; then
  # shellcheck disable=SC1090
  source "$APP_DIR/.env.secrets"
fi
set +a

PROD_URL="${PHOENIX_URL:-http://localhost:9740}"
TEST_URL="${PHOENIX_TEST_URL:-http://localhost:9741}"

prod_json=$(curl -fsS -u ":${PHOENIX_PASSWORD:?missing PHOENIX_PASSWORD}" "$PROD_URL/getbalance")
test_json=$(curl -fsS -u ":${PHOENIX_TEST_PASSWORD:?missing PHOENIX_TEST_PASSWORD}" "$TEST_URL/getbalance")

printf '%s\t%s\t%s\n' "$HOSTNAME" "main" "$(echo "$prod_json" | jq -r '.balanceSat')"
printf '%s\t%s\t%s\n' "$HOSTNAME" "test" "$(echo "$test_json" | jq -r '.balanceSat')"
EOF
}

captain_rows="$(fetch_host_balances captain)"
lion_rows="$(fetch_host_balances lion)"
all_rows="$(printf '%s\n%s\n' "$captain_rows" "$lion_rows")"
total="$(printf '%s\n' "$all_rows" | awk -F '\t' '{sum += $3} END {print sum}')"

printf '%-24s  %-6s  %12s\n' "Host" "Wallet" "Balance (sats)"
printf '%-24s  %-6s  %12s\n' "------------------------" "------" "--------------"
while IFS=$'\t' read -r host wallet balance; do
  printf '%-24s  %-6s  %12s\n' "$host" "$wallet" "$balance"
done <<< "$all_rows"
printf '\n%-24s  %-6s  %12s\n' "TOTAL" "" "$total"
