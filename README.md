# 402ai.net — Open AI Gateway

Pay crypto. Access AI APIs. No signup. No KYC.

402ai.net is a Lightning-native AI gateway with two payment modes:
- L402 pay-per-request (`HTTP 402` + Lightning invoice) on every paid endpoint when called without a token
- Prepaid topup tokens (`abl_...`) for lower-latency funded usage and marketplace identity

## Quick Start (30 seconds)

```bash
# 1) Top up once and claim a prepaid token
TOPUP=$(curl -sS -X POST https://402ai.net/api/v1/topup \
  -H "Content-Type: application/json" \
  -d '{"amount_usd":1.20}')
echo "$TOPUP" | jq .

# 2) Use token as OpenAI-compatible API key on unified /api/v1
TOKEN="abl_..."
curl -sS -X POST https://402ai.net/api/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"model":"gpt-4o-mini","messages":[{"role":"user","content":"hello"}]}'
```

## Features

- 350+ AI models across OpenAI, Anthropic, OpenRouter, and xAI
- Bitcoin Lightning L402 flow across the paid API surface
- Prepaid balance + bearer token mode
- Multi-crypto topup through SideShift (BTC, ETH, USDC, XMR, SOL, and more)
- Task Marketplace with escrow lifecycle
- Transparent usage-based pricing (`pricing.yaml`)
- Open source FastAPI + React + MCP ecosystem

## Integrations

| Tool | Configuration |
|---|---|
| Cursor | Base URL `https://402ai.net/api/v1`, key `abl_...` |
| Claude Code (MCP) | `npx 402ai-mcp` (or `alittlebitofmoney-mcp`) with `ALBOM_BASE_URL=https://402ai.net` |
| Aider | `--openai-api-base https://402ai.net/api/v1 --openai-api-key abl_...` |
| OpenWebUI | Add OpenAI-compatible connection to `https://402ai.net/api/v1` |
| Python SDK | `OpenAI(base_url="https://402ai.net/api/v1", api_key="abl_...")` |
| Node SDK | `new OpenAI({ baseURL: "https://402ai.net/api/v1", apiKey: "abl_..." })` |

Full guides: `https://402ai.net/doc`

## API Reference

- Human docs: [https://402ai.net/doc](https://402ai.net/doc)
- Live catalog: [https://402ai.net/api/v1/catalog](https://402ai.net/api/v1/catalog)
- OpenAPI spec: [https://402ai.net/openapi.json](https://402ai.net/openapi.json)
- Agent docs: [https://402ai.net/llms.txt](https://402ai.net/llms.txt)
- Manual verification checklist: [`MANUAL_TEST_CHECKLIST.md`](./MANUAL_TEST_CHECKLIST.md)

## Pricing

All rates are defined in [`pricing.yaml`](./pricing.yaml) and converted to sats at runtime with BTC/USD pricing.
The catalog and accounting model are USD-native; sats are a settlement/display conversion for Lightning and topup flows.
Variable-cost L402 requests use a conservative estimate based on current input plus requested or default output-token caps. Token-backed variable-cost requests reconcile against actual usage after the response. If a token is underfunded, the API currently returns `insufficient_balance`; refill the same token and retry.

## Documentation Discipline

Keep [`ARCHITECTURE.md`](./ARCHITECTURE.md) accurate when request flow, payment behavior, or public API shape changes.
Keep [`WORKLOG.md`](./WORKLOG.md) current for meaningful implementation and rollout changes.

## Self-Hosting

### Backend

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# fill required values
uvicorn server:app --host 127.0.0.1 --port 3000
```

### Frontend

```bash
cd frontend
npm install
npm run build
```

## Architecture

```text
Client/Agent
   |
   |  POST /api/v1/... 
   v
402ai FastAPI Gateway
   |-- Auth: X-Token or L402
   |-- Pricing: pricing.yaml + live BTC/USD
   |-- Payments: Phoenix (Lightning) + SideShift (crypto swaps)
   |-- Storage: Supabase (balances + task marketplace state)
   v
Upstream Providers (OpenAI / Anthropic / OpenRouter / xAI / ...)
```

## Repository Layout

- `server.py` — FastAPI gateway
- `config.yaml` — provider/endpoint configuration
- `pricing.yaml` — centralized pricing model
- `lib/` — payment, storage, pricing, and integrations
- `frontend/` — Vite/React application
- `scripts/` — smoke tests, monitoring, automation scripts
- `tests/` — pytest suite (mock-heavy)

## Testing

### Fast mock-heavy CI tests

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest tests -v
```

### Live smoke tests (paid)

```bash
./scripts/test.sh https://402ai.net
./scripts/test_topup.sh https://402ai.net
./e2e-test-all.sh https://402ai.net
./e2e-test-hire.sh https://402ai.net
```

Recommended rollout order:
1. Keep CI mock-heavy for low cost and deterministic checks.
2. Run limited live paid smoke tests on deploys.
3. Run full paid end-to-end suites on a scheduled cadence or release gates.

## Deployment

```bash
./deploy.sh beta   # captain -> alittlebitofmoney.com
./deploy.sh prod   # lion -> 402ai.net
```

Both targets deploy to `/home/abm/402ai`.

## Security

- Do not commit secrets (`.env`, `.env.secrets`, keys)
- Use `.env.example` templates
- Rotate keys immediately if leaked

## License

MIT (see [`LICENSE`](./LICENSE)).
