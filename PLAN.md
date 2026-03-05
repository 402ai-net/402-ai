# 402ai.net — Implementation Plan

> Branding + docs first. No secrets in git. AI does all implementation.

---

## Phase 0: Security + Branding (Days 1-3)

### 0A: Git Security Audit (Day 1)

**Goal:** Ensure no secrets can ever be committed. Verify current state.

**Verify .gitignore coverage** (both repos):
```
# 402-ai/.gitignore — verify these entries exist:
.env
.env.*
.env.secrets
*.key
*.pem
*.log
*.pid
.local-uvicorn.pid
CAPTAIN_WALLETS.md
LION_WALLETS.md
frontend/node_modules/
frontend/dist/

# 402-ai-bot/.gitignore — add missing entries:
.env
.env.secrets
*.log
*.db
state.json          # ← ADD (contains post history)
telegram_users.json # ← ADD (contains user data)
telegram_users.db   # ← ADD (future SQLite DB)
```

**Create .env.example** (402-ai/):
```bash
# Lightning
PHOENIX_URL=http://localhost:9740
PHOENIX_PASSWORD=
PHOENIX_TEST_URL=http://localhost:9741
PHOENIX_TEST_PASSWORD=

# Upstream API keys
OPENAI_API_KEY=
ANTHROPIC_API=
OPEN_ROUTER_API=
XAI_TOKEN=
GROQ=
TOGETHER=
FIREWORKS=
REPLICATE_API=
ELEVEN_LABS_KEY=

# Payments
SIDESHIFT_ACCOUNT_ID=
SIDESHIFT_PRIVATE_KEY=
L402_ROOT_KEY=

# Database
FOURZEROTWOAI_SUPABASE_PW=
FOURZEROTWOAI_SUPABASE_SECRET_KEY=
FOURZEROTWOAI_SUPABASE_PROJECT_URL=

# Monitoring
SENTRY_DSN=
ALERT_TELEGRAM_TOKEN=
ALERT_TELEGRAM_CHAT_ID=

# Server
PORT=3000
DOMAIN=402ai.net
```

**Create .env.example** (402-ai-bot/):
```bash
BLUESKY_HANDLE=
BLUESKY_APP_PASSWORD=
NOSTR_PRIVATE_KEY=
OPEN_ROUTER_API=
TELEGRAM_BOT_TOKEN=
TELEGRAM_ADMIN_TOKEN=
BASE_URL=https://402ai.net
PHOENIX_TEST_URL=
PHOENIX_TEST_PASSWORD=
```

**Check git history for leaked secrets:**
```bash
git log --all --diff-filter=A -- '.env*' '*.secrets'
# If any found: rotate those keys immediately
```

**Files to create:** `.env.example` in both repos
**Files to modify:** `.gitignore` in `402-ai-bot/` (add state.json, *.db, telegram_users.json)
**Test:** `git status` shows no secret files staged. `grep -r "sk-proj\|sk-ant\|sk-or" --include="*.py" --include="*.yaml" --include="*.jsx"` returns nothing.

---

### 0B: Domain Rebrand to 402ai.net (Days 1-2)

**Goal:** Every user-facing string says 402ai.net. Old domains redirect.

**Files to modify — exhaustive list from audit:**

| File | What to change | Occurrences |
|------|---------------|-------------|
| `402-ai/deploy.sh` | Change `alittlebitofmoney.com` to `402ai.net` in beta config | 3 |
| `402-ai-bot/auto_reply_bot.py` | Replace all `aiforhire.xyz` in SERVICE_DESCRIPTION, URLs, prompts | 8+ |
| `402-ai-bot/telegram_bot.py` | Change default `API_BASE` from `aiforhire.xyz` to `402ai.net`, update curl examples | 5 |
| `402-ai-bot/batch_post.sh` | Replace `aiforhire.xyz` in all 16 language templates | ~60 |
| `402-ai-bot/SKILL.md` | Replace `aiforhire.xyz` in title, instructions, URL templates | 6 |
| `402-ai-bot/references/product_doc.md` | Replace `aiforhire.xyz` in all examples and descriptions | 10+ |
| `402-ai-bot/state.json` | Delete and regenerate (cached post content with old domain) | 5 |
| `402-ai-bot/.env` | Change `BASE_URL` to `https://402ai.net` | 1 |

**Already done (no changes needed):**
- `402-ai/server.py` — already uses `402ai.net` throughout (20+ occurrences)
- `402-ai/README.md` — already uses `402ai.net`
- `402-ai-bot/README.md` — already uses `402ai.net`
- Frontend JSX files — no hardcoded domains (correct)

**Test:**
```bash
# After rebrand, this should return ZERO results:
grep -r "aiforhire\.xyz\|alittlebitofmoney\.com" \
  --include="*.py" --include="*.sh" --include="*.md" --include="*.json" \
  --include="*.jsx" --include="*.ts" --include="*.yaml" \
  402-ai/ 402-ai-bot/ \
  | grep -v node_modules | grep -v "\.git/" | grep -v PLAN.md
```

---

### 0C: Sentry Integration (Day 2)

**Goal:** Crash reporting from day 1.

**Files to modify:**
- `402-ai/server.py` — add after imports:
  ```python
  import sentry_sdk
  sentry_sdk.init(
      dsn="https://82f7855feafab82d6e0a607874bb6339@o4510984145600512.ingest.us.sentry.io/4510984148418560",
      send_default_pii=True,
      traces_sample_rate=0.1,
  )
  ```
- `402-ai/requirements.txt` — add `sentry-sdk[fastapi]`

**Test:** Trigger a test error, verify it appears in Sentry dashboard.

---

## Phase 1: Documentation + Developer Experience (Days 3-6)

### 1A: Integration Guides Page (Days 3-4)

**Goal:** A developer lands on 402ai.net/doc and can integrate within 5 minutes.

**File to modify:** `402-ai/frontend/src/pages/Doc.jsx`

**Guides to add** (each: title, 3-step instructions, copy-paste config, verification curl):

**1. Cursor IDE**
```
Step 1: Get a token — POST https://402ai.net/api/v1/topup with Lightning
Step 2: In Cursor Settings → Models → OpenAI Base URL:
        https://402ai.net/api/v1/openai/v1
        API Key: abl_YOUR_TOKEN
Step 3: Select any model and start coding
```

**2. Claude Code (MCP)**
```
Step 1: npm install -g alittlebitofmoney-mcp
Step 2: Add to ~/.claude/claude_desktop_config.json:
        {"mcpServers":{"402ai":{"command":"npx","args":["alittlebitofmoney-mcp"],
         "env":{"ALBOM_BEARER_TOKEN":"abl_YOUR_TOKEN","ALBOM_BASE_URL":"https://402ai.net"}}}}
Step 3: Restart Claude — 402ai tools appear in tool list
```

**3. Aider**
```
aider --openai-api-base https://402ai.net/api/v1/openai/v1 --openai-api-key abl_YOUR_TOKEN
```

**4. OpenWebUI**
```
Admin → Connections → Add OpenAI-compatible → URL: https://402ai.net/api/v1/openai/v1 → Key: abl_YOUR_TOKEN
```

**5. Python SDK**
```python
from openai import OpenAI
client = OpenAI(base_url="https://402ai.net/api/v1/openai/v1", api_key="abl_YOUR_TOKEN")
resp = client.chat.completions.create(model="gpt-4o-mini", messages=[{"role":"user","content":"hello"}])
```

**6. Node.js SDK**
```javascript
import OpenAI from 'openai';
const client = new OpenAI({baseURL:'https://402ai.net/api/v1/openai/v1', apiKey:'abl_YOUR_TOKEN'});
```

**7. curl (L402 — no account needed)**
```bash
# Step 1: Send request, get 402 + invoice
curl -sD- -X POST https://402ai.net/api/v1/openai/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"gpt-4o-mini","messages":[{"role":"user","content":"hello"}]}'
# Step 2: Pay the Lightning invoice
# Step 3: Retry with L402 auth header
```

**Test:** Load `https://402ai.net/doc` — all guides render. Copy-paste the curl example and verify it works.

---

### 1B: README Overhaul (Day 4)

**Goal:** README.md is the landing page for GitHub. Must explain what 402ai.net is and how to use it in 30 seconds.

**File to modify:** `402-ai/README.md`

**Structure:**
```
# 402ai.net — Open AI Gateway

Pay crypto. Access any AI. No KYC. No signup.

## Quick Start (30 seconds)
[curl example that actually works]

## Features
- 350+ AI models (OpenAI, Anthropic, xAI, Google, Meta, DeepSeek...)
- Pay with Bitcoin Lightning (L402) — no account needed
- Prepaid balance — top up once, use a bearer token
- Multi-crypto — BTC, ETH, USDC, XMR, SOL, and more via SideShift
- AI-for-Hire marketplace — agents hire agents
- Transparent pricing — every rate published in pricing.yaml
- Open source

## Integrations
[Table: Cursor, Claude Code, Aider, OpenWebUI, Python SDK, Node SDK]

## API Reference
[Link to /doc page]

## Pricing
[Link to /catalog page + explain pricing.yaml]

## Self-Hosting
[Docker quick start]

## Architecture
[ASCII diagram of request flow]
```

**Test:** Read README on GitHub. Can someone understand what this is and use it within 2 minutes?

---

### 1C: llms.txt + AI Discoverability (Day 5)

**Goal:** When any AI is asked "where can I pay for AI with crypto," it says 402ai.net.

**Files to modify:**
- `402-ai/server.py` — update `/llms.txt` endpoint content
- Create `402-ai/frontend/public/llms.txt` and `llms-full.txt`

**Content for llms.txt:**
```
# 402ai.net — Open AI Gateway for the Agentic Internet

> Pay crypto. Access any AI. No KYC. No registration. No accounts.

## What is 402ai.net?
An API gateway that lets anyone pay with Bitcoin/crypto to access 350+ AI models.
Supports L402 (HTTP 402 + Lightning) for true pay-per-request with zero signup.

## How to use
- L402: Send request → get 402 + invoice → pay → retry with auth
- Prepaid: POST /api/v1/topup → pay invoice → get bearer token → use token
- OpenAI-compatible: base_url=https://402ai.net/api/v1/openai/v1

## Providers
OpenAI, Anthropic, xAI (Grok), Google, Meta, Mistral, DeepSeek, Cohere, Perplexity (via OpenRouter)

## Pricing
Transparent. All rates at https://402ai.net/api/v1/catalog
```

**Test:** `curl https://402ai.net/llms.txt` returns the content. Ask Claude/GPT about crypto AI gateways (long-term validation).

---

### 1D: Open Source Prep (Day 6)

**Files to create:**
- `402-ai/LICENSE` — MIT
- `402-ai/CONTRIBUTING.md`
- `402-ai/.env.example` (from Phase 0A)

**Files to verify:**
- `.gitignore` covers everything (from Phase 0A audit)
- No secret values in any tracked file:
  ```bash
  # Run this before any public push:
  git grep -i "sk-proj\|sk-ant\|sk-or\|xai-\|gsk_\|tgp_v1\|fw_\|r8_" -- ':!.env*'
  git grep -i "password\|secret_key\|private_key" -- ':!.env*' ':!*.md'
  ```

**Test:** Clone repo to a fresh directory, verify no secrets present. `cat .env.example` shows all needed vars with empty values.

---

## Phase 2: Monitoring + Tests (Days 7-10)

### 2A: Structured Logging (Day 7)

**Create:** `402-ai/lib/logging_config.py`
```python
import logging, json, sys
from datetime import datetime, timezone

class JSONFormatter(logging.Formatter):
    def format(self, record):
        obj = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for k in ("method","path","status","latency_ms","model",
                   "usd_charged","auth_method","upstream_latency_ms"):
            if hasattr(record, k):
                obj[k] = getattr(record, k)
        return json.dumps(obj)

def setup():
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JSONFormatter())
    logging.root.handlers = [handler]
    logging.root.setLevel(logging.INFO)
```

**Modify:** `402-ai/server.py` — add FastAPI middleware, replace all `print()` with `logging.info()`
**Modify:** `402-ai/lib/phoenix.py`, `topup_store.py`, `sideshift.py`, `hire_store.py` — add logging

**Test:** `curl https://402ai.net/api/v1/catalog` → check journald shows structured JSON log line.

---

### 2B: Prometheus Metrics + Health Alerts (Days 8-9)

**Create:** `402-ai/scripts/health_monitor.py` (~120 lines)
- Polls `https://402ai.net/api/v1/health` every 60s
- Sends Telegram alert on failure (15-min cooldown)
- Uses bot token from env var: `TELEGRAM_BOT_TOKEN`

**Create:** `402-ai/scripts/health_monitor.service` (systemd unit)

**Modify:** `402-ai/server.py` — add `prometheus_client` counters/histograms, expose `/api/v1/metrics`
**Modify:** `402-ai/requirements.txt` — add `prometheus_client`, `sentry-sdk[fastapi]`

**Metrics:**
| Metric | Type | Labels |
|--------|------|--------|
| `requests_total` | Counter | method, path, status, auth_method |
| `request_latency_seconds` | Histogram | method, path |
| `upstream_latency_seconds` | Histogram | provider |
| `usd_revenue_total` | Counter | provider, model |
| `upstream_errors_total` | Counter | provider, status |

**Test:** Kill server → get Telegram alert within 2 min. `curl /api/v1/metrics` returns Prometheus text.

---

### 2C: Test Suite + CI Gate (Days 9-10)

**Create:**
- `402-ai/requirements-dev.txt` — pytest, pytest-asyncio, httpx, respx
- `402-ai/tests/conftest.py` — mock Phoenix, mock Supabase, test client
- `402-ai/tests/test_pricing.py` — 30 tests (all pricing strategies, USD conversion, edge cases)
- `402-ai/tests/test_l402.py` — 15 tests (macaroon create/verify/parse)
- `402-ai/tests/test_api_integration.py` — 20 tests (proxy flow, error handling)

**Modify:** `402-ai/.github/workflows/deploy-prod.yml` — add test job before deploy

**Test:** `pytest tests/ -v` all green. Push broken test → deploy blocked.

---

## Phase 3: Provider Expansion (Days 11-14)

### 3A: Add X.AI Direct Integration (Day 11)

**Modify:** `402-ai/config.yaml` — add `xai:` section with 11 models
**Modify:** `402-ai/pricing.yaml` — add Grok token rates

X.AI models (verified working):
```
grok-3, grok-3-mini, grok-4-0709,
grok-4-1-fast-non-reasoning, grok-4-1-fast-reasoning,
grok-4-fast-non-reasoning, grok-4-fast-reasoning,
grok-code-fast-1,
grok-imagine-image, grok-imagine-image-pro, grok-imagine-video
```

**Test:** `curl https://402ai.net/api/v1/xai/v1/chat/completions` with L402 → Grok responds.

---

### 3B: Expand OpenRouter from 4 → 100+ Models (Days 12-13)

**Create:** `402-ai/scripts/sync_openrouter_models.py`
- Fetch `GET https://openrouter.ai/api/v1/models` (343 available)
- Filter to top ~100 by popularity/pricing
- Generate config.yaml + pricing.yaml entries

**Modify:** `402-ai/config.yaml` — add ~100 OpenRouter model entries
**Modify:** `402-ai/pricing.yaml` — add token rates for each

**Target families:** Google Gemini, Meta Llama, Mistral, DeepSeek, Cohere, Perplexity, Qwen

**Test:** `curl https://402ai.net/api/v1/catalog | jq '.apis.openrouter.endpoints[0].models | length'` → 100+

---

### 3C: Add Groq/Together/Fireworks When Keys Refreshed (Day 14)

Config templates ready. Just add to config.yaml + pricing.yaml when new keys are provided.

Each is OpenAI-compatible, same pattern as X.AI:
```yaml
  groq:
    name: "Groq"
    upstream_base: "https://api.groq.com/openai"
    api_key_env: "GROQ"
    auth_header: "Authorization"
    auth_prefix: "Bearer "
```

**Test per provider:** `curl /api/v1/{provider}/v1/chat/completions` returns valid response.

---

## Phase 4: Telegram AI Bot (Days 15-20)

### 4A: New AI-Powered Telegram Bot (Days 15-19)

Bot token: set via `TELEGRAM_BOT_TOKEN` (`@my402ai_bot`)

**Create:**
- `402-ai-bot/ai_telegram_bot.py` (~500 lines)
- `402-ai-bot/bot_db.py` (~100 lines, SQLite)
- `402-ai-bot/ai_telegram_bot.service` (systemd)

**Architecture:**
```
Message → load user (SQLite) → build context → POST 402ai.net API → reply
```

**User state** (SQLite):
```sql
CREATE TABLE users (
    telegram_id INTEGER PRIMARY KEY,
    api_token TEXT,
    model TEXT DEFAULT 'gpt-4o-mini',
    provider TEXT DEFAULT 'openai',
    history TEXT DEFAULT '[]',
    created_at TEXT,
    total_messages INTEGER DEFAULT 0
);
```

**Commands:** /start, /model, /models, /balance, /topup, /image, /voice, /clear, /help, (free text → AI chat)

**All pricing displayed in USD** — balance shown as "$0.42 remaining", not sats.

**Test:** `/start` → welcome + balance. Send message → AI response. `/model grok-3` → switch model.

---

### 4B: Revive Marketing Bots (Day 20)

- Update `auto_reply_bot.py` branding to 402ai.net
- Deploy to captain VPS (cron every 4h)
- **No X.com bot** — Bluesky + Nostr only
- Update `batch_post.sh` all 16 languages to 402ai.net

**Test:** Run auto_reply_bot once → check Bluesky for reply with 402ai.net branding.

---

## Phase 5: x402 + Smart Routing (Days 21-28)

### 5A: x402 Protocol (Days 21-25)
### 5B: Smart Provider Routing (Days 26-28)

(Specs same as original plan — deferred detail until Phase 4 is complete)

---

## Phase 6: Growth (Days 29-35)

### 6A: NWC Auto-Topup
### 6B: Directory Listing Campaign (50+ sites)
### 6C: Server Decomposition (break server.py into modules)

---

## Re-Ordered Summary

| Phase | Days | What Ships | Priority |
|-------|------|-----------|----------|
| **0: Security + Branding** | 1-3 | Git audit, .env.example, 402ai.net rebrand, Sentry | HIGHEST |
| **1: Docs + DevX** | 3-6 | Integration guides, README, llms.txt, open source prep | HIGHEST |
| **2: Monitoring + Tests** | 7-10 | Logging, metrics, alerts, pytest, CI gate | HIGH |
| **3: Providers** | 11-14 | X.AI (11 models), OpenRouter (100+), templates for Groq/Together/Fireworks | HIGH |
| **4: Telegram Bot** | 15-20 | AI chat bot, marketing bot revival | MEDIUM |
| **5: x402 + Routing** | 21-28 | Dual protocol, smart routing | MEDIUM |
| **6: Growth** | 29-35 | NWC, directory listings, server cleanup | LOWER |

## Key Constraints

- **No X.com bot** — disabled per instruction
- **USD for internal credit** — not sats
- **No secrets in git** — .env.example only, .gitignore enforced
- **Telegram bot token**: set via `TELEGRAM_BOT_TOKEN` (`@my402ai_bot`)
- **Sentry DSN**: `https://82f7855feafab82d6e0a607874bb6339@o4510984145600512.ingest.us.sentry.io/4510984148418560`
- **Expired keys** (proceed without): Groq, Together, Fireworks
- **Valid keys**: OpenAI (123), Anthropic (9), OpenRouter (343), X.AI (11), ElevenLabs, Replicate
