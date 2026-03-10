# ARCHITECTURE

## Public Surface

- Unified API base URL: `https://402ai.net/api/v1`
- Human start path: `/topup`
- Human docs: `/doc`
- Live pricing catalog: `/api/v1/catalog` and `/catalog`
- Task Marketplace: `/api/v1/ai-for-hire/...`
- Agent discovery: `/llms.txt`, `/llms-full.txt`, `/openapi.json`

## Request Flow

1. Client sends an OpenAI-compatible request to `/api/v1/...`.
2. The gateway validates the request against `config.yaml`.
3. Payment selection is resolved:
   - if a bearer token exists and the linked account can cover the estimate, balance is used
   - if no token is present, any paid endpoint can settle through `L402`
   - variable-cost `L402` uses a conservative estimate from current input plus requested or default output-token caps
4. The gateway proxies to the configured upstream provider.
5. Token-backed usage-based endpoints reconcile the final amount after the upstream response.

## Pricing Model

- Source of truth: [`pricing.yaml`](./pricing.yaml)
- Accounting unit: USD
- Settlement/display conversion: sats, derived from live BTC/USD plus markup
- `/catalog` should present USD-first pricing because internal accounting is USD-native

## Pricing Types

- `token_usage`: input/output token rates with estimate-first settlement and post-response reconciliation
- `image_generation`: per-image pricing by model/quality/size
- `tts`: per-character pricing
- `audio_transcription`: per-minute estimate from uploaded audio
- `embedding`: per-input-token estimate
- `video_generation`: per-second pricing
- `flat`: fixed per-request price

## Identity

- Auth credentials: bearer token or `X-Token`
- Current identity model: one token maps to one account
- Canonical internal actor identity: `account_id`

## Marketplace

- Task posting fee target: `$0.05`, converted to sats at runtime
- Quote submission fee target: `$0.01`, converted to sats at runtime
- Escrow remains sats-denominated inside the marketplace ledger

## Documentation Rule

When the request path, pricing behavior, settlement logic, or public endpoints change, update this file and [`WORKLOG.md`](./WORKLOG.md) in the same change.
