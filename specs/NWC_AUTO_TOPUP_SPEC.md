# NWC Auto-Topup Spec

**Status:** Draft
**Date:** 2026-03-09
**Author:** AI
**Codebase ref:** `server.py`, `lib/topup_store.py`, `lib/phoenix.py`

---

## 1. Overview

Nostr Wallet Connect (NWC) auto-topup enables agent wallets to automatically replenish their 402ai prepaid balance when it drops below a configurable threshold. An agent connects once via NWC, sets balance thresholds and spending limits, and the server handles the rest — checking balances, generating Lightning invoices, and publishing NWC `pay_invoice` events to the agent's wallet.

This removes the single biggest friction point for autonomous agents: running out of balance mid-workflow.

### User Flow

1. Agent calls `POST /api/v1/nwc/connect` with an NWC connection URI (`nostr+walletconnect://...`)
2. Agent configures thresholds via `POST /api/v1/nwc/settings` (e.g., "top up $2 when balance drops below $0.50")
3. Background task polls balances every 60s
4. When balance < threshold → create Phoenix invoice → publish NWC `pay_invoice` event → wait for payment → credit account via existing `claim_topup_invoice`
5. Agent can disconnect via `DELETE /api/v1/nwc/connect`

---

## 2. Architecture

```
┌─────────────────────────┐
│   Background Task       │
│   (asyncio, 60s loop)   │
│                         │
│  1. Query accounts with │
│     NWC enabled +       │
│     balance < threshold │
│                         │
│  2. For each:           │
│     a. Create invoice   │◄── lib/phoenix.py:PhoenixClient.create_invoice()
│     b. Publish NWC      │
│        pay_invoice      │◄── lib/nwc.py (new)
│     c. Wait for payment │
│     d. Claim topup      │◄── lib/topup_store.py:claim_topup_invoice()
│                         │
└─────────────────────────┘

┌─────────────────────────┐
│   New API Endpoints     │
│                         │
│  POST   /nwc/connect    │  Store encrypted NWC URI
│  POST   /nwc/settings   │  Set thresholds + limits
│  DELETE /nwc/connect    │  Remove NWC connection
│  GET    /nwc/status     │  View current config + last topup
└─────────────────────────┘
```

### Key Design Decisions

- **Server-side NWC**: The 402ai server holds the NWC connection string and initiates payments on behalf of the agent. This is the only viable design for truly autonomous agents.
- **Invoice-based**: We create real Lightning invoices via Phoenix (reusing existing `create_topup_invoice` path), then ask the NWC wallet to pay them. This means the existing claim flow handles crediting.
- **Polling, not websocket**: Background task polls balances on a fixed interval. Simpler, avoids connection management complexity.

---

## 3. API Changes

All endpoints require `X-Token` auth (existing `_resolve_token()` in `server.py:782`).

### 3.1 `POST /api/v1/nwc/connect`

Connect an NWC wallet for auto-topup.

**Request:**
```json
{
  "nwc_uri": "nostr+walletconnect://relay.example.com?secret=...",
  "label": "My Alby Wallet"
}
```

**Response (200):**
```json
{
  "status": "connected",
  "account_id": "uuid",
  "relay": "relay.example.com",
  "label": "My Alby Wallet",
  "connected_at": "2026-03-09T12:00:00Z"
}
```

**Validation:**
- `nwc_uri` must start with `nostr+walletconnect://`
- Parse and validate relay URL, pubkey, and secret from the URI
- Test connectivity: send `get_info` NWC request to verify the wallet responds
- Reject if account already has an active NWC connection (must disconnect first)

**Security:**
- The NWC URI contains the wallet's secret key. It MUST be encrypted at rest (AES-256-GCM with a key derived from `L402_ROOT_KEY`).
- Never log or return the full NWC URI after initial connection.

### 3.2 `POST /api/v1/nwc/settings`

Configure auto-topup behavior.

**Request:**
```json
{
  "enabled": true,
  "threshold_usd_micros": 500000,
  "topup_amount_usd_micros": 2000000,
  "max_daily_topups": 10,
  "max_daily_usd_micros": 20000000
}
```

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `enabled` | bool | true | Master switch |
| `threshold_usd_micros` | int | 500000 | Trigger topup when balance_usd_micros < this ($0.50) |
| `topup_amount_usd_micros` | int | 2000000 | Amount to top up each time ($2.00) |
| `max_daily_topups` | int | 10 | Max topup events per 24h rolling window |
| `max_daily_usd_micros` | int | 20000000 | Max USD spent on topups per 24h ($20.00) |

**Response (200):** Returns the full settings object with current values.

**Validation:**
- `threshold_usd_micros` must be >= 100000 ($0.10) and <= 50000000 ($50)
- `topup_amount_usd_micros` must be >= 500000 ($0.50) and <= 100000000 ($100)
- `topup_amount_usd_micros` must be > `threshold_usd_micros`
- `max_daily_topups` must be 1–50
- `max_daily_usd_micros` must be >= `topup_amount_usd_micros` and <= 500000000 ($500)

### 3.3 `DELETE /api/v1/nwc/connect`

Disconnect NWC wallet and disable auto-topup.

**Response (200):**
```json
{
  "status": "disconnected",
  "account_id": "uuid"
}
```

Deletes the encrypted NWC URI and sets `enabled = false` on settings. Idempotent.

### 3.4 `GET /api/v1/nwc/status`

View current NWC configuration and recent topup history.

**Response (200):**
```json
{
  "connected": true,
  "relay": "relay.example.com",
  "label": "My Alby Wallet",
  "settings": { ... },
  "last_topup": {
    "amount_usd_micros": 2000000,
    "amount_sats": 2000,
    "status": "completed",
    "created_at": "2026-03-09T11:55:00Z"
  },
  "daily_stats": {
    "topup_count": 3,
    "total_usd_micros": 6000000
  }
}
```

---

## 4. Database Changes

### 4.1 New table: `nwc_connections`

```sql
CREATE TABLE nwc_connections (
  account_id UUID PRIMARY KEY REFERENCES accounts(id),
  nwc_uri_encrypted BYTEA NOT NULL,
  nwc_uri_nonce BYTEA NOT NULL,
  relay TEXT NOT NULL,
  wallet_pubkey TEXT NOT NULL,
  label TEXT NOT NULL DEFAULT '',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

### 4.2 New table: `nwc_settings`

```sql
CREATE TABLE nwc_settings (
  account_id UUID PRIMARY KEY REFERENCES accounts(id),
  enabled BOOLEAN NOT NULL DEFAULT true,
  threshold_usd_micros BIGINT NOT NULL DEFAULT 500000
    CHECK (threshold_usd_micros >= 100000 AND threshold_usd_micros <= 50000000),
  topup_amount_usd_micros BIGINT NOT NULL DEFAULT 2000000
    CHECK (topup_amount_usd_micros >= 500000 AND topup_amount_usd_micros <= 100000000),
  max_daily_topups INT NOT NULL DEFAULT 10
    CHECK (max_daily_topups >= 1 AND max_daily_topups <= 50),
  max_daily_usd_micros BIGINT NOT NULL DEFAULT 20000000
    CHECK (max_daily_usd_micros <= 500000000),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

### 4.3 New table: `nwc_topup_log`

```sql
CREATE TABLE nwc_topup_log (
  id BIGSERIAL PRIMARY KEY,
  account_id UUID NOT NULL REFERENCES accounts(id),
  payment_hash TEXT NOT NULL,
  amount_sats BIGINT NOT NULL,
  amount_usd_micros BIGINT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending', 'paid', 'failed', 'timeout')),
  nwc_event_id TEXT,
  error_message TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  completed_at TIMESTAMPTZ
);

CREATE INDEX idx_nwc_topup_log_account_daily
  ON nwc_topup_log (account_id, created_at DESC);
```

### 4.4 Schema migration

Add to `lib/topup_store.py:_ensure_schema()` (after line 618) or create new `lib/nwc_store.py` with its own `ensure_schema()` called from `server.py` startup.

**Recommended:** Create `lib/nwc_store.py` as a separate module to keep `topup_store.py` focused.

---

## 5. Implementation Steps

### Step 1: `lib/nwc.py` — NWC Protocol Client (~200 lines)

Minimal NWC client that:
- Parses `nostr+walletconnect://` URIs into (relay, pubkey, secret)
- Connects to relay via websocket
- Publishes NIP-47 encrypted `pay_invoice` events
- Waits for response event (with timeout)
- Publishes `get_info` for connection verification

Dependencies: `websockets`, `secp256k1` (or `pynostr`), existing `cryptography` for AES.

Key functions:
```python
class NWCClient:
    def __init__(self, relay: str, pubkey: str, secret: str): ...
    async def get_info(self) -> dict: ...
    async def pay_invoice(self, bolt11: str) -> dict: ...
```

### Step 2: `lib/nwc_store.py` — Data Access (~250 lines)

```python
class NWCStore:
    def __init__(self, pool: asyncpg.Pool, encryption_key: bytes): ...
    async def ensure_schema(self) -> None: ...
    async def save_connection(self, account_id: str, nwc_uri: str, relay: str, pubkey: str, label: str) -> dict: ...
    async def get_connection(self, account_id: str) -> Optional[dict]: ...
    async def delete_connection(self, account_id: str) -> None: ...
    async def get_settings(self, account_id: str) -> dict: ...
    async def update_settings(self, account_id: str, **kwargs) -> dict: ...
    async def get_accounts_needing_topup(self) -> List[dict]: ...
    async def log_topup_attempt(self, account_id: str, payment_hash: str, amount_sats: int, amount_usd_micros: int) -> int: ...
    async def update_topup_status(self, log_id: int, status: str, nwc_event_id: str = None, error: str = None) -> None: ...
    async def get_daily_stats(self, account_id: str) -> dict: ...
```

Encryption: AES-256-GCM using `L402_ROOT_KEY` passed through HKDF to derive a specific NWC encryption key.

`get_accounts_needing_topup()` query:
```sql
SELECT a.id, a.balance_usd_micros, s.topup_amount_usd_micros, c.nwc_uri_encrypted, c.nwc_uri_nonce, c.relay
FROM accounts a
JOIN nwc_settings s ON s.account_id = a.id AND s.enabled = true
JOIN nwc_connections c ON c.account_id = a.id
WHERE GREATEST(COALESCE(a.balance_usd_micros, 0) - COALESCE(a.debt_usd_micros, 0), 0) < s.threshold_usd_micros
```

### Step 3: Background Task (~100 lines)

Add to `server.py` startup (alongside existing `@app.on_event("startup")`):

```python
async def _nwc_auto_topup_loop():
    """Background task: check balances and trigger NWC topups."""
    while True:
        try:
            accounts = await nwc_store.get_accounts_needing_topup()
            for acct in accounts:
                await _process_nwc_topup(acct)
        except Exception:
            logger.exception("nwc_auto_topup_error")
        await asyncio.sleep(60)

async def _process_nwc_topup(acct: dict):
    """Single topup cycle for one account."""
    # 1. Check daily limits
    daily = await nwc_store.get_daily_stats(acct["account_id"])
    if daily["count"] >= acct["max_daily_topups"]:
        return
    if daily["total_usd_micros"] + acct["topup_amount_usd_micros"] > acct["max_daily_usd_micros"]:
        return

    # 2. Convert USD to sats
    amount_sats = await pricing_engine.usd_micros_to_sats(acct["topup_amount_usd_micros"])

    # 3. Create Phoenix invoice (reuse existing flow)
    invoice = await phoenix_client.create_invoice(amount_sats=amount_sats, description="nwc_auto_topup")
    payment_hash = invoice["paymentHash"]

    # 4. Record in topup_invoices (reuse existing topup_store)
    await topup_store.create_topup_invoice(payment_hash, amount_sats, acct["account_id"], acct["topup_amount_usd_micros"])

    # 5. Log the attempt
    log_id = await nwc_store.log_topup_attempt(acct["account_id"], payment_hash, amount_sats, acct["topup_amount_usd_micros"])

    # 6. Decrypt NWC URI and publish pay_invoice
    nwc_uri = nwc_store.decrypt_uri(acct["nwc_uri_encrypted"], acct["nwc_uri_nonce"])
    nwc_client = NWCClient.from_uri(nwc_uri)
    try:
        result = await asyncio.wait_for(nwc_client.pay_invoice(invoice["serialized"]), timeout=120)
        preimage = result["preimage"]

        # 7. Claim the topup (reuse existing flow)
        # Derive payment_hash from preimage, then claim
        await topup_store.claim_topup_invoice(payment_hash, token=None)  # account_id already linked
        await nwc_store.update_topup_status(log_id, "paid", nwc_event_id=result.get("event_id"))
    except asyncio.TimeoutError:
        await nwc_store.update_topup_status(log_id, "timeout")
    except Exception as e:
        await nwc_store.update_topup_status(log_id, "failed", error=str(e))
```

### Step 4: API Endpoints (~150 lines)

Add to `server.py` after the existing hire endpoints (after line ~2900):

```python
@app.post("/api/v1/nwc/connect")
@app.post("/api/v1/nwc/settings")
@app.delete("/api/v1/nwc/connect")
@app.get("/api/v1/nwc/status")
```

All require token auth via `_resolve_token()` and `topup_store.get_account_id_by_token()`.

### Step 5: Wire Up

- Initialize `NWCStore` in `server.py` startup (after `topup_store.startup()`)
- Start background task via `asyncio.create_task(_nwc_auto_topup_loop())`
- Add shutdown handler to cancel the task

---

## 6. Integration with Existing Topup Flow

The NWC auto-topup reuses the existing topup pipeline from `lib/topup_store.py`:

1. **Invoice creation**: `topup_store.create_topup_invoice()` (line 312) — stores the pending invoice with `account_id` pre-linked
2. **Invoice claim**: `topup_store.claim_topup_invoice()` (line 375) — credits `balance_sats` and `balance_usd_micros`, handles debt repayment
3. **Usage logging**: Already handled by `claim_topup_invoice` which inserts into `usage_log`

The NWC layer only adds: (a) deciding WHEN to create invoices, (b) getting them PAID via NWC instead of manual user payment.

---

## 7. Security Considerations

### 7.1 NWC URI Storage
- **Encryption**: AES-256-GCM. Key derived from `L402_ROOT_KEY` via HKDF with salt `b"nwc-encryption-key"`.
- **Nonce**: Unique 12-byte nonce per connection, stored alongside ciphertext.
- **Key rotation**: If `L402_ROOT_KEY` changes, all NWC connections become invalid (acceptable — agents reconnect).

### 7.2 Spending Limits
- `max_daily_topups` hard cap at 50 per 24h rolling window
- `max_daily_usd_micros` hard cap at $500/day (500000000 micros)
- `topup_amount_usd_micros` hard cap at $100/topup
- Server-side enforcement in background task — cannot be bypassed by API calls

### 7.3 Rate Limiting
- Background task processes one account at a time (no parallel NWC calls)
- 60-second polling interval prevents hammering wallets
- Failed attempts counted toward daily limits to prevent retry storms

### 7.4 NWC Relay Trust
- Only connect to relays specified in the NWC URI (user's choice)
- Timeout all relay connections at 30s
- Do not persist relay connections between topup cycles

### 7.5 Audit Trail
- Every topup attempt logged in `nwc_topup_log` with status, timestamps, and error messages
- Daily stats queryable via `GET /nwc/status`

---

## 8. Test Plan

### 8.1 Unit Tests (`tests/test_nwc_store.py`)

| Test | Description |
|------|-------------|
| `test_save_and_retrieve_connection` | Round-trip encryption/decryption of NWC URI |
| `test_delete_connection` | Verify URI is removed and settings disabled |
| `test_get_accounts_needing_topup_filters_correctly` | Only returns enabled accounts below threshold |
| `test_daily_stats_rolling_window` | Counts only last 24h of topups |
| `test_daily_limit_enforcement` | Rejects when count or USD limit exceeded |
| `test_settings_validation` | Rejects invalid threshold/amount combinations |
| `test_encryption_uses_unique_nonce` | Two saves produce different ciphertext |

### 8.2 Unit Tests (`tests/test_nwc_client.py`)

| Test | Description |
|------|-------------|
| `test_parse_nwc_uri` | Extracts relay, pubkey, secret from valid URI |
| `test_parse_nwc_uri_invalid` | Rejects malformed URIs |
| `test_pay_invoice_event_format` | Verifies NIP-47 event structure |
| `test_pay_invoice_timeout` | Handles relay non-response |

### 8.3 Integration Tests (`tests/test_nwc_api.py`)

| Test | Description |
|------|-------------|
| `test_connect_requires_auth` | 401 without token |
| `test_connect_validates_uri` | 400 for non-NWC URIs |
| `test_connect_success` | 200, stores connection |
| `test_connect_rejects_duplicate` | 409 if already connected |
| `test_settings_update` | Updates thresholds, returns new values |
| `test_settings_validation_ranges` | Rejects out-of-range values |
| `test_disconnect_removes_connection` | 200, subsequent status shows disconnected |
| `test_disconnect_idempotent` | 200 even when not connected |
| `test_status_shows_daily_stats` | Returns count and total from log |

### 8.4 Background Task Tests (`tests/test_nwc_topup_loop.py`)

| Test | Description |
|------|-------------|
| `test_topup_triggered_below_threshold` | Mock balance below threshold → invoice created → NWC called |
| `test_topup_skipped_above_threshold` | Balance above threshold → no action |
| `test_topup_respects_daily_count_limit` | After N topups, skips even if below threshold |
| `test_topup_respects_daily_usd_limit` | USD limit exceeded → skips |
| `test_topup_handles_nwc_timeout` | NWC timeout → logged as 'timeout', no credit |
| `test_topup_handles_nwc_failure` | NWC error → logged as 'failed', no credit |
| `test_topup_credits_on_success` | Successful NWC pay → claim_topup_invoice called → balance increased |

---

## 9. Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| NWC wallet goes offline | Topup fails, agent runs out of balance | Log failures, expose in status endpoint. Agent can monitor and reconnect. |
| NWC relay unreliable | Topup timeouts | 30s relay timeout, 120s payment timeout. Retry next cycle. |
| Wallet drains (compromised server) | Agent loses funds | Hard daily caps ($500 max). Encryption at rest. Audit log. |
| `L402_ROOT_KEY` leaked | All NWC URIs decryptable | Already critical secret. Use HKDF-derived subkey so NWC key differs from macaroon key. |
| High DB load from polling | Slow queries on accounts table | Single indexed query per 60s cycle. Negligible compared to API traffic. |
| NWC protocol changes | Client breaks | Pin to NIP-47 spec. Minimal implementation surface. |

---

## 10. Dependencies

- `websockets` (Python websocket client for NWC relay communication)
- `secp256k1` or `pynostr` (Nostr event signing and NIP-04/NIP-44 encryption)
- `cryptography` (AES-256-GCM for NWC URI storage — likely already installed)

---

## 11. Estimated Effort

| Component | Estimate |
|-----------|----------|
| `lib/nwc.py` — NWC protocol client | 2 days |
| `lib/nwc_store.py` — Data access + encryption | 1 day |
| API endpoints in `server.py` | 0.5 day |
| Background task | 1 day |
| Tests | 1.5 days |
| Integration testing with real NWC wallet | 1 day |
| **Total** | **~7 days** |
