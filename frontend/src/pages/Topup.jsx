import { useState, useEffect, useRef, useCallback } from 'react';
import { QRCodeSVG } from 'qrcode.react';

const TOKEN_KEY = 'abl_token';
const COINS_CACHE_KEY = 'topup_supported_coins_v1';
const COINS_CACHE_TTL_MS = 30 * 60 * 1000;
const PRESET_COINS = [
  { coin: 'BTC', network: 'bitcoin', name: 'Bitcoin (on-chain)' },
  { coin: 'ETH', network: 'ethereum', name: 'Ethereum' },
  { coin: 'USDC', network: 'ethereum', name: 'USDC (Ethereum)' },
  { coin: 'USDC', network: 'solana', name: 'USDC (Solana)' },
  { coin: 'USDT', network: 'tron', name: 'USDT (Tron)' },
  { coin: 'USDT', network: 'ethereum', name: 'USDT (Ethereum)' },
  { coin: 'SOL', network: 'solana', name: 'Solana' },
  { coin: 'XMR', network: 'monero', name: 'Monero' },
  { coin: 'DOGE', network: 'dogecoin', name: 'Dogecoin' },
  { coin: 'LTC', network: 'litecoin', name: 'Litecoin' },
  { coin: 'AVAX', network: 'avax', name: 'Avalanche' },
];

function readCachedCoins() {
  try {
    const raw = localStorage.getItem(COINS_CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed?.coins)) return null;
    const updatedAt = Number(parsed.updatedAt || 0);
    if (updatedAt > 0 && Date.now() - updatedAt <= COINS_CACHE_TTL_MS) {
      return parsed.coins;
    }
    return null;
  } catch {
    return null;
  }
}

function mergeCoins(staticCoins, liveCoins) {
  const byKey = new Map();
  (liveCoins || []).forEach((coin) => {
    byKey.set(`${coin.coin}-${coin.network}`.toUpperCase(), coin);
  });
  return staticCoins.map((coin) => {
    const live = byKey.get(`${coin.coin}-${coin.network}`.toUpperCase());
    return live ? { ...coin, ...live } : coin;
  });
}

function copyToClipboard(text, setCopied) {
  navigator.clipboard.writeText(text).then(() => {
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  });
}

function formatUsd(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) {
    return '$0.00';
  }
  return `$${num.toFixed(2)}`;
}

function formatUsdMicros(micros) {
  const num = Number(micros);
  if (!Number.isFinite(num)) {
    return '$0.00';
  }
  return `$${(num / 1_000_000).toFixed(2)}`;
}

function buildQuickStartSnippets(token) {
  return {
    curl: `API="https://402ai.net"
TOKEN="${token}"

curl -sS -X POST "$API/api/v1/chat/completions" \\
  -H "Content-Type: application/json" \\
  -H "Authorization: Bearer $TOKEN" \\
  -d '{
    "model":"gpt-4o-mini",
    "messages":[{"role":"user","content":"Reply with exactly: hello"}]
  }' | jq .`,
    python: `from openai import OpenAI

client = OpenAI(
    base_url="https://402ai.net/api/v1",
    api_key="${token}",
)

resp = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Reply with exactly: hello"}],
)
print(resp.choices[0].message.content)`,
  };
}

/* ── Step 1: Amount form ──────────────────────────────── */

function AmountForm({ onInvoice, onSwap }) {
  const [amount, setAmount] = useState('');
  const [token, setToken] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [balance, setBalance] = useState(null);
  const [balanceLoading, setBalanceLoading] = useState(false);
  const [payMethod, setPayMethod] = useState('lightning');
  const [coins, setCoins] = useState(() => readCachedCoins() || PRESET_COINS);
  const [refundAddress, setRefundAddress] = useState('');

  useEffect(() => {
    const saved = localStorage.getItem(TOKEN_KEY);
    if (saved) setToken(saved);
  }, []);

  // Render preset list immediately, then optionally refresh metadata in background.
  useEffect(() => {
    if (readCachedCoins()) {
      return undefined;
    }
    const controller = new AbortController();
    fetch('/api/v1/topup/coins', { signal: controller.signal })
      .then(r => r.ok ? r.json() : null)
      .then((data) => {
        if (!Array.isArray(data?.coins)) return;
        const merged = mergeCoins(PRESET_COINS, data.coins);
        setCoins(merged);
        try {
          localStorage.setItem(
            COINS_CACHE_KEY,
            JSON.stringify({ updatedAt: Date.now(), coins: merged }),
          );
        } catch {
          // ignore storage errors
        }
      })
      .catch(() => {});
    return () => controller.abort();
  }, []);

  async function checkBalance() {
    if (!token.trim()) return;
    setBalance(null);
    setError('');
    setBalanceLoading(true);
    try {
      const res = await fetch('/api/v1/ai-for-hire/me', {
        headers: { 'X-Token': token.trim() },
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.error?.message || 'Token not found');
        return;
      }
      setBalance(data.balance_sats);
    } catch {
      setError('Network error');
    } finally {
      setBalanceLoading(false);
    }
  }

async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    const usd = Number.parseFloat(amount);
    if (!Number.isFinite(usd) || usd <= 0) {
      setError('Enter a valid USD amount (greater than $0.00)');
      return;
    }

    setLoading(true);
    try {
      const headers = { 'Content-Type': 'application/json' };
      if (token.trim()) headers['X-Token'] = token.trim();

      if (payMethod === 'lightning') {
        const res = await fetch('/api/v1/topup', {
          method: 'POST',
          headers,
          body: JSON.stringify({ amount_usd: usd }),
        });
        const data = await res.json();
        if (!res.ok && res.status !== 402) {
          setError(data.error?.message || 'Request failed');
          return;
        }
        onInvoice({ ...data, token: token.trim() });
      } else {
        // Crypto swap
        const selected = coins.find(
          c => `${c.coin}-${c.network}` === payMethod
        );
        if (!selected) {
          setError('Select a valid payment method');
          return;
        }
        const body = {
          amount_usd: usd,
          deposit_coin: selected.coin,
          deposit_network: selected.network,
        };
        if (refundAddress.trim()) body.refund_address = refundAddress.trim();

        const res = await fetch('/api/v1/topup/swap', {
          method: 'POST',
          headers,
          body: JSON.stringify(body),
        });
        const data = await res.json();
        if (!res.ok) {
          setError(data.error?.message || 'Swap request failed');
          return;
        }
        onSwap({ ...data, token: token.trim() });
      }
    } catch {
      setError('Network error — is the server running?');
    } finally {
      setLoading(false);
    }
  }

  const isSwap = payMethod !== 'lightning';

  return (
    <form className="topup-form feature-card" onSubmit={handleSubmit}>
      <label className="topup-label">Payment method</label>
      <div className="pay-method-pills">
        <button
          type="button"
          className={`pay-pill${payMethod === 'lightning' ? ' pay-pill-active' : ''}`}
          onClick={() => setPayMethod('lightning')}
        >
          Lightning
        </button>
        {coins.map(c => {
          const key = `${c.coin}-${c.network}`;
          return (
            <button
              type="button"
              key={key}
              className={`pay-pill${payMethod === key ? ' pay-pill-active' : ''}`}
              onClick={() => setPayMethod(key)}
            >
              {c.coin}
              {(c.network !== c.coin.toLowerCase()) && (
                <span className="pay-pill-network">{c.network}</span>
              )}
            </button>
          );
        })}
      </div>

      <label className="topup-label" htmlFor="amount">
        Amount (USD)
      </label>
      <input
        id="amount"
        className="topup-input"
        type="number"
        min="0.01"
        step="0.01"
        placeholder="e.g. 1.00"
        value={amount}
        onChange={(e) => setAmount(e.target.value)}
        autoFocus
      />

      {isSwap && (
        <>
          <label className="topup-label" htmlFor="refund">
            Refund address <span className="topup-optional">(optional)</span>
          </label>
          <input
            id="refund"
            className="topup-input topup-input-mono"
            type="text"
            placeholder="Your return address if swap fails"
            value={refundAddress}
            onChange={(e) => setRefundAddress(e.target.value)}
          />
        </>
      )}

      <label className="topup-label" htmlFor="token">
        Existing token <span className="topup-optional">(optional)</span>
      </label>
      <div className="topup-token-row">
        <input
          id="token"
          className="topup-input topup-input-mono"
          type="text"
          placeholder="abl_..."
          value={token}
          onChange={(e) => { setToken(e.target.value); setBalance(null); }}
        />
        <button
          className="copy-btn"
          type="button"
          disabled={!token.trim() || balanceLoading}
          onClick={checkBalance}
        >
          {balanceLoading ? '...' : 'Check Balance'}
        </button>
      </div>

      {balance !== null && (
        <span className="pill pill-bitcoin">{balance} sats</span>
      )}

      {error && <p className="topup-error">{error}</p>}

      <button className="btn-primary topup-submit" type="submit" disabled={loading}>
        {loading
          ? (isSwap ? 'Creating swap...' : 'Creating invoice...')
          : (isSwap ? 'Get Deposit Address' : 'Get Invoice')
        }
      </button>
    </form>
  );
}

/* ── Step 2: Invoice + QR (Lightning) ─────────────────── */

function InvoiceView({ invoice, onClaim, onBack }) {
  const { invoice: bolt11, payment_hash, amount_sats, amount_usd, expires_in } = invoice;
  const [copied, setCopied] = useState(false);
  const [remaining, setRemaining] = useState(expires_in || 600);
  const deadline = useRef(Date.now() + (expires_in || 600) * 1000);

  // Countdown timer
  useEffect(() => {
    const tick = setInterval(() => {
      const left = Math.max(0, Math.round((deadline.current - Date.now()) / 1000));
      setRemaining(left);
      if (left === 0) clearInterval(tick);
    }, 1000);
    return () => clearInterval(tick);
  }, []);

  // Poll for payment confirmation
  useEffect(() => {
    if (!payment_hash) return;
    let cancelled = false;

    const poll = setInterval(async () => {
      if (cancelled) return;
      try {
        const headers = {};
        if (invoice.token) headers['X-Token'] = invoice.token;
        const res = await fetch(`/api/v1/topup/status/${payment_hash}`, { headers });
        const data = await res.json();
        if (!cancelled && data.status === 'paid') {
          clearInterval(poll);
          onClaim(data);
        }
      } catch {
        // ignore, keep polling
      }
    }, 3000);

    return () => { cancelled = true; clearInterval(poll); };
  }, [payment_hash, invoice.token, onClaim]);

  const qrValue = `lightning:${bolt11.toUpperCase()}`;
  const mins = Math.floor(remaining / 60);
  const secs = remaining % 60;

  return (
    <div className="topup-invoice">
      <div className="topup-qr-container feature-card">
        <QRCodeSVG value={qrValue} size={240} bgColor="#161c24" fgColor="#c9d1d9" />
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: '1rem', margin: '1rem 0', flexWrap: 'wrap' }}>
        <span className="pill pill-bitcoin">{formatUsd(amount_usd)}</span>
        <span className="pill">{amount_sats} sats</span>
        <span className={`pill ${remaining === 0 ? 'pill-cancelled' : ''}`}>
          {remaining === 0 ? 'Expired' : `${mins}:${String(secs).padStart(2, '0')}`}
        </span>
      </div>

      <div className="code-card">
        <div className="code-head">
          <span>BOLT11 Invoice</span>
          <button className="copy-btn" onClick={() => copyToClipboard(bolt11, setCopied)}>
            {copied ? 'Copied!' : 'Copy'}
          </button>
        </div>
        <pre>{bolt11}</pre>
      </div>

      <p className="topup-waiting">Waiting for payment...</p>

      <button className="topup-back" onClick={onBack}>
        &larr; Back
      </button>
    </div>
  );
}

/* ── Step 2b: Swap Deposit View ───────────────────────── */

const SWAP_STEPS = ['Deposit', 'Confirm', 'Convert', 'Settle'];

function swapStepIndex(status) {
  switch (status) {
    case 'waiting': return 0;
    case 'pending': return 1;
    case 'processing': return 2;
    case 'settling': return 3;
    case 'paid': return 4;
    default: return 0;
  }
}

function SwapDepositView({ swap, onClaim, onBack }) {
  const {
    shift_id,
    deposit_address,
    deposit_amount,
    deposit_coin,
    deposit_network,
    expires_at,
    amount_sats,
    amount_usd,
  } = swap;
  const [copied, setCopied] = useState(false);
  const [copiedAddr, setCopiedAddr] = useState(false);
  const [status, setStatus] = useState('waiting');
  const [remaining, setRemaining] = useState(null);
  const deadline = useRef(expires_at ? new Date(expires_at).getTime() : Date.now() + 15 * 60 * 1000);

  // Countdown timer
  useEffect(() => {
    const update = () => {
      const left = Math.max(0, Math.round((deadline.current - Date.now()) / 1000));
      setRemaining(left);
      return left;
    };
    update();
    const tick = setInterval(() => {
      if (update() === 0) clearInterval(tick);
    }, 1000);
    return () => clearInterval(tick);
  }, []);

  // Poll swap status
  useEffect(() => {
    if (!shift_id) return;
    let cancelled = false;

    const poll = setInterval(async () => {
      if (cancelled) return;
      try {
        const headers = {};
        if (swap.token) headers['X-Token'] = swap.token;
        const res = await fetch(`/api/v1/topup/swap/status/${shift_id}`, { headers });
        const data = await res.json();
        if (cancelled) return;
        setStatus(data.status || 'waiting');
        if (data.status === 'paid') {
          clearInterval(poll);
          onClaim(data);
        }
      } catch {
        // ignore, keep polling
      }
    }, 5000);

    return () => { cancelled = true; clearInterval(poll); };
  }, [shift_id, swap.token, onClaim]);

  const currentStep = swapStepIndex(status);
  const mins = remaining !== null ? Math.floor(remaining / 60) : '--';
  const secs = remaining !== null ? remaining % 60 : '--';
  const isExpired = remaining === 0;
  const isFailed = status === 'expired' || status === 'refunded';

  const coinLabel = `${deposit_coin}` + (deposit_network !== deposit_coin.toLowerCase() ? ` (${deposit_network})` : '');

  return (
    <div className="topup-invoice">
      {/* Status progress bar */}
      <div className="swap-progress">
        {SWAP_STEPS.map((label, i) => (
          <div key={label} className={`swap-progress-step${i <= currentStep ? ' swap-progress-active' : ''}${i < currentStep ? ' swap-progress-done' : ''}`}>
            <div className="swap-progress-dot" />
            <span>{label}</span>
          </div>
        ))}
      </div>

      {/* Deposit card */}
      <div className="swap-deposit-card feature-card">
        <p className="swap-deposit-label">
          Send exactly
        </p>
        <p className="swap-deposit-amount">
          {deposit_amount} {deposit_coin}
        </p>
        <p className="swap-deposit-sublabel">
          to receive <span style={{ color: 'var(--accent)' }}>{formatUsd(amount_usd)}</span>
          {' '}({amount_sats} sats)
        </p>
      </div>

      {/* QR code for deposit address */}
      <div className="topup-qr-container feature-card">
        <QRCodeSVG value={deposit_address} size={200} bgColor="#161c24" fgColor="#c9d1d9" />
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: '1rem', margin: '1rem 0', flexWrap: 'wrap' }}>
        <span className="pill pill-bitcoin">{coinLabel}</span>
        <span className={`pill ${isExpired || isFailed ? 'pill-cancelled' : ''}`}>
          {isFailed ? status : isExpired ? 'Expired' : `${mins}:${String(secs).padStart(2, '0')}`}
        </span>
      </div>

      {/* Deposit address */}
      <div className="code-card">
        <div className="code-head">
          <span>Deposit Address</span>
          <button className="copy-btn" onClick={() => copyToClipboard(deposit_address, setCopiedAddr)}>
            {copiedAddr ? 'Copied!' : 'Copy'}
          </button>
        </div>
        <pre>{deposit_address}</pre>
      </div>

      {/* Deposit amount copy */}
      <div className="code-card" style={{ marginTop: '0.5rem' }}>
        <div className="code-head">
          <span>Exact Amount</span>
          <button className="copy-btn" onClick={() => copyToClipboard(deposit_amount, setCopied)}>
            {copied ? 'Copied!' : 'Copy'}
          </button>
        </div>
        <pre>{deposit_amount} {deposit_coin}</pre>
      </div>

      {!isFailed && !isExpired && (
        <p className="topup-waiting">
          {status === 'waiting' ? 'Waiting for deposit...' :
           status === 'pending' ? 'Deposit detected, confirming...' :
           status === 'processing' ? 'Converting to Bitcoin...' :
           status === 'settling' ? 'Paying Lightning invoice...' :
           'Processing...'}
        </p>
      )}

      <button className="topup-back" onClick={onBack}>
        &larr; Back
      </button>
    </div>
  );
}

/* ── Step 3: Token result ─────────────────────────────── */

function TokenResult({ result, onAgain }) {
  const [copied, setCopied] = useState(false);
  const snippets = buildQuickStartSnippets(result.token);

  useEffect(() => {
    if (result.token) localStorage.setItem(TOKEN_KEY, result.token);
  }, [result.token]);

  return (
    <div className="topup-result">
      <div className="feature-card" style={{ textAlign: 'center', marginBottom: '1.5rem' }}>
        <p style={{ color: 'var(--accent)', fontSize: '2rem', fontWeight: 700, margin: '0 0 0.25rem' }}>
          {formatUsdMicros(result.balance_usd_micros)}
        </p>
        <p style={{ color: 'var(--muted)', margin: 0, fontSize: '0.9rem' }}>
          Current balance ({result.balance_sats} sats)
        </p>
      </div>

      <div className="code-card">
        <div className="code-head">
          <span>Your API Token</span>
          <button className="copy-btn" onClick={() => copyToClipboard(result.token, setCopied)}>
            {copied ? 'Copied!' : 'Copy'}
          </button>
        </div>
        <pre>{result.token}</pre>
      </div>

      <div className="preimage-callout" style={{ marginTop: '1rem' }}>
        <strong>Token ready.</strong> It has been saved to this browser. Use it as <span className="inline-code">Authorization: Bearer {result.token}</span> for API calls or <span className="inline-code">X-Token: {result.token}</span> for marketplace/account actions.
      </div>

      <div className="grid md:grid-cols-2 gap-4" style={{ marginTop: '1.5rem' }}>
        <div className="feature-card">
          <h3>Next Step for Humans</h3>
          <p>Use the token with any OpenAI-compatible client or run the test call below.</p>
          <div className="home-cta-row">
            <a className="btn-primary" href="/catalog">Browse Models</a>
            <a className="btn-secondary" href="/doc">Read the Guide</a>
          </div>
        </div>
        <div className="feature-card">
          <h3>Next Step for Agents</h3>
          <p>Discover routes and payment modes via the machine-readable surfaces, then reuse this token for authenticated calls.</p>
          <div className="home-path-list">
            <span className="pill">/llms.txt</span>
            <span className="pill">/llms-full.txt</span>
            <span className="pill">/openapi.json</span>
          </div>
        </div>
      </div>

      <div className="topup-result-snippets">
        <div className="code-card">
          <div className="code-head">
            <span>Test with curl</span>
          </div>
          <pre>{snippets.curl}</pre>
        </div>
        <div className="code-card">
          <div className="code-head">
            <span>Use with Python SDK</span>
          </div>
          <pre>{snippets.python}</pre>
        </div>
      </div>

      <div className="home-cta-row" style={{ marginTop: '1.5rem' }}>
        <button className="btn-primary topup-submit" onClick={onAgain}>
          Top up again
        </button>
        <a className="btn-secondary" href="/ai-for-hire">
          Open Marketplace
        </a>
      </div>
    </div>
  );
}

/* ── Main page ────────────────────────────────────────── */

export default function Topup() {
  const [step, setStep] = useState(1);
  const [invoice, setInvoice] = useState(null);
  const [swap, setSwap] = useState(null);
  const [result, setResult] = useState(null);

  const handleInvoice = useCallback((data) => {
    setInvoice(data);
    setStep(2);
  }, []);

  const handleSwap = useCallback((data) => {
    setSwap(data);
    setStep('2b');
  }, []);

  const handleClaim = useCallback((data) => {
    setResult(data);
    setStep(3);
  }, []);

  const handleAgain = useCallback(() => {
    setInvoice(null);
    setSwap(null);
    setResult(null);
    setStep(1);
  }, []);

  return (
    <>
      <header className="page-header">
        <h1>Top Up</h1>
        <p>Fund a reusable token for API calls and marketplace identity with Lightning or any supported cryptocurrency.</p>
      </header>

      {step === 1 && <AmountForm onInvoice={handleInvoice} onSwap={handleSwap} />}
      {step === 2 && <InvoiceView invoice={invoice} onClaim={handleClaim} onBack={() => setStep(1)} />}
      {step === '2b' && <SwapDepositView swap={swap} onClaim={handleClaim} onBack={() => setStep(1)} />}
      {step === 3 && <TokenResult result={result} onAgain={handleAgain} />}
    </>
  );
}
