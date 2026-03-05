# Deployment Report (2026-03-04)

## Scope Executed
- Deferred plan phases 4 and 5 as requested.
- Enforced secret hygiene (no committed runtime secrets).
- Standardized runtime path to `/home/abm/402ai` for both `captain` and `lion`.
- Kept beta domain on `alittlebitofmoney.com`.
- Used mock-heavy local tests plus limited live paid smoke tests.
- Included `402-ai-mcp` compatibility updates and validation.

## Changes Completed
- Removed hardcoded Telegram bot token references from `PLAN.md`; replaced with `TELEGRAM_BOT_TOKEN` env var guidance.
- Added/updated env templates and `.gitignore` protections (including bot state/db artifacts).
- Kept deploy target path standardized in deploy config: `/home/abm/402ai` (beta + prod).
- Deployed latest code to both hosts:
  - Beta: `captain` -> `alittlebitofmoney.com`
  - Prod: `lion` -> `402ai.net`
- Repaired Phoenix auth on both hosts by restoring valid `PHOENIX_*` secrets in remote `.env.secrets`.
- Updated `captain` path layout by repointing legacy app dir to standardized path:
  - `/home/abm/alittlebitofmoney -> /home/abm/402ai`

## Test Evidence

### Local tests/build
- `402-ai`: `38 passed`
- `402-ai-bot`: `6 passed`
- `402-ai-mcp`: `13 passed`
- Frontend build: success (`vite build`)
- `402-ai-mcp` TypeScript build: success (`tsc`)

### Live smoke checks
- Health endpoint:
  - `https://alittlebitofmoney.com/api/v1/health` -> `status=ok`
  - `https://402ai.net/api/v1/health` -> `status=ok`
- Metrics endpoint:
  - both domains return Prometheus text metrics
- Agent docs:
  - `/llms.txt` and `/llms-full.txt` reachable on prod
- Catalog:
  - providers include `anthropic, fireworks, groq, openai, openrouter, together, xai`
  - OpenRouter model count on prod: `111`

### Limited paid smoke (live)
- L402 flow on prod:
  - Step1 unauth request -> `402` with invoice/macaroon
  - Invoice paid via Phoenix test wallet
  - Step3 replay with `Authorization: L402 ...` -> `200`
- Topup flow on prod:
  - `POST /api/v1/topup` -> invoice challenge
  - paid invoice + `POST /api/v1/topup/claim` -> token + balance
  - bearer call succeeds (`200`)
  - balance decremented as expected (`20 -> 18` sats after one call)
- L402 flow on beta:
  - payment challenge and invoice payment work
  - replay currently returns `502` due missing upstream provider API keys on beta host

## Current Known Blockers / Follow-ups
- SideShift swap is not yet live-configured:
  - `POST /api/v1/topup/swap` returns `swap_unavailable`
  - root cause: `SIDESHIFT_ACCOUNT_ID` missing in runtime env (private key exists on prod).
- Update (2026-03-04): Beta host provider API keys were synced into `/home/abm/402ai/.env.secrets` and beta L402 paid replay now returns `200` for `gpt-4o-mini`.
- `captain` has a root-owned legacy unit (`alittlebitofmoney.service`). Runtime is standardized by symlink/path and active process uses `/home/abm/402ai`, but full unit-file cleanup requires root/sudo on captain.

## Answer: Does bot need Phoenix wallet?
- Marketing/announcement bots (`auto_reply_bot.py`, `telegram_bot.py`, posting scripts) do **not** require Phoenix wallet access.
- Marketplace automation (`marketplace_bot.py`, `seed_marketplace.py`) **does** require `PHOENIX_TEST_URL` + `PHOENIX_TEST_PASSWORD` because it pays invoices and tops up tokens.
- Practical placement:
  - If running only marketing + monitoring bots: can run on `macmini`.
  - If running marketplace/payment bot flows: run on `lion` (or any host with Phoenix test wallet access).

## Self-Verification Checklist (copy/paste)

### 1) Local test matrix
```bash
cd /Users/biubiu/alittlebitofmoney/402-ai
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/pytest tests -q

cd /Users/biubiu/alittlebitofmoney/402-ai-bot
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
.venv/bin/pytest tests -q

cd /Users/biubiu/alittlebitofmoney/402-ai-mcp
npm test
npm run build

cd /Users/biubiu/alittlebitofmoney/402-ai/frontend
npm run build
```

### 2) Deploy both targets
```bash
cd /Users/biubiu/alittlebitofmoney/402-ai
./deploy.sh beta
./deploy.sh prod
```

### 3) Confirm standardized runtime path
```bash
ssh captain 'ss -ltnp | grep :3000; readlink -f /proc/$(ss -ltnp | awk "/127.0.0.1:3000/{print \$NF}" | sed -E "s/.*pid=([0-9]+).*/\1/" | head -1)/cwd'
ssh lion 'ss -ltnp | grep :3000; readlink -f /proc/$(ss -ltnp | awk "/127.0.0.1:3000/{print \$NF}" | sed -E "s/.*pid=([0-9]+).*/\1/" | head -1)/cwd'
```
Expected: `/home/abm/402ai` on both.

### 4) Health/docs/metrics smoke
```bash
curl -fsS https://alittlebitofmoney.com/api/v1/health | jq .
curl -fsS https://402ai.net/api/v1/health | jq .
curl -fsS https://402ai.net/llms.txt | sed -n '1,12p'
curl -fsS https://402ai.net/llms-full.txt | sed -n '1,12p'
curl -fsS https://402ai.net/api/v1/metrics | sed -n '1,20p'
```

### 5) L402 payment smoke (no token)
```bash
curl -sS -D - -o /tmp/l402.json -X POST https://402ai.net/api/v1/openai/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"gpt-4o-mini","messages":[{"role":"user","content":"ping"}]}' | sed -n '1,20p'
cat /tmp/l402.json
```
Expected: HTTP `402` with invoice and `WWW-Authenticate: L402 ...`.

### 6) Topup + claim smoke (prod)
```bash
curl -sS -X POST https://402ai.net/api/v1/topup \
  -H 'Content-Type: application/json' \
  -d '{"amount_sats":10}'
```
Expected: `payment_required` response with invoice + claim URL.

### 7) SideShift status check
```bash
curl -sS -X POST https://402ai.net/api/v1/topup/swap \
  -H 'Content-Type: application/json' \
  -d '{"deposit_coin":"BTC","deposit_network":"BTC","amount_sats":100}'
```
Expected currently: `swap_unavailable` until `SIDESHIFT_ACCOUNT_ID` is configured.
