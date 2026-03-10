# Manual Test Checklist

Use this after a deploy to verify the public site and core payment flows.

## Public Site

1. Open `https://402ai.net`
2. Confirm the page title is `402ai.net | Lightning-Native AI Gateway and Task Marketplace`
3. Confirm the homepage visibly presents:
   - `Use the API`
   - `Hire or Work on Tasks`
   - `L402 Pay-Per-Request`
   - `Prepaid Token`

## Docs and Discovery

1. Open `https://402ai.net/doc`
2. Confirm the `Payment Semantics` section exists
3. Confirm it states:
   - all paid endpoints can return an L402 challenge without a token
   - variable-cost L402 uses a conservative estimate
   - token-backed variable-cost requests reconcile after the response
   - underfunded token requests return `insufficient_balance`
4. Open `https://402ai.net/llms.txt`
5. Confirm it mentions:
   - unified API
   - task marketplace
   - L402 on any paid endpoint without a token
   - variable-cost estimate semantics
6. Open `https://402ai.net/openapi.json`
7. Confirm it loads successfully

## Catalog

1. Open `https://402ai.net/catalog`
2. Confirm model rows render
3. Confirm the intro text mentions:
   - all paid endpoints can start with L402 without a token
   - variable-cost L402 is estimate-based
   - token-backed variable-cost requests reconcile against actual usage

## Live API Checks

### Variable-Cost No-Token 402

```bash
curl -sD- -X POST https://402ai.net/api/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"gpt-4o-mini","messages":[{"role":"user","content":"hello"}]}'
```

Confirm:
- HTTP status is `402`
- body contains `"status":"payment_required"`
- headers include `WWW-Authenticate`, `X-Lightning-Invoice`, and `X-Price-Sats`

### Deterministic No-Token 402

```bash
curl -sD- -X POST https://402ai.net/api/v1/images/generations \
  -H 'Content-Type: application/json' \
  -d '{"model":"gpt-image-1-mini","prompt":"a neon bitcoin logo","size":"1024x1024"}'
```

Confirm:
- HTTP status is `402`
- invoice headers are present

## Topup UI

1. Open `https://402ai.net/topup`
2. Confirm invoice generation works
3. Confirm the success state shows:
   - the claimed token
   - next-step snippets
4. Confirm no stale `AI for Hire` wording appears in visible UI

## Marketplace UI

1. Open `https://402ai.net/ai-for-hire`
2. Confirm visible UI uses `Marketplace` / `Task Marketplace`

## Static HTML

1. View source for `/`
2. Confirm the raw HTML has a clean `<title>...</title>` tag
3. View source for `/doc`
4. Confirm the raw HTML title is also clean
