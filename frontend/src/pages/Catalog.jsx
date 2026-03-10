import { Helmet } from 'react-helmet-async';
import CodeTabs from '../components/CodeTabs';
import { useCatalog } from '../hooks/useCatalog';

const SDK_QUICK_TABS = [
  {
    label: 'python',
    language: 'python',
    code: `from openai import OpenAI

client = OpenAI(
    base_url="https://402ai.net/api/v1",
    api_key="abl_your_token_here",
)

resp = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "hello"}],
)
print(resp.choices[0].message.content)`,
  },
  {
    label: 'javascript',
    language: 'javascript',
    code: `import OpenAI from "openai";

const client = new OpenAI({
  baseURL: "https://402ai.net/api/v1",
  apiKey: "abl_your_token_here",
});

const resp = await client.chat.completions.create({
  model: "gpt-4o-mini",
  messages: [{ role: "user", content: "hello" }],
});
console.log(resp.choices[0].message.content);`,
  },
  {
    label: 'curl',
    language: 'bash',
    code: `API="https://402ai.net"
TOKEN="abl_your_token_here"

curl -sS "$API/api/v1/models" | jq '.data[:5]'

curl -sS -X POST "$API/api/v1/chat/completions" \\
  -H "Content-Type: application/json" \\
  -H "Authorization: Bearer $TOKEN" \\
  -d '{"model":"gpt-4o-mini","messages":[{"role":"user","content":"hello"}]}' | jq .`,
  },
];

function formatUpdated(updatedAt) {
  if (!updatedAt) {
    return 'updated time unavailable';
  }

  const updatedMs = Date.parse(updatedAt);
  if (Number.isNaN(updatedMs)) {
    return `updated ${updatedAt}`;
  }

  const diffMinutes = Math.max(0, Math.floor((Date.now() - updatedMs) / 60_000));
  if (diffMinutes < 1) {
    return 'updated just now';
  }
  if (diffMinutes === 1) {
    return 'updated 1 min ago';
  }
  if (diffMinutes < 60) {
    return `updated ${diffMinutes} min ago`;
  }

  const diffHours = Math.floor(diffMinutes / 60);
  if (diffHours === 1) {
    return 'updated 1 hour ago';
  }
  return `updated ${diffHours} hours ago`;
}

function formatUsd(value, digits = 2) {
  if (typeof value !== 'number' || Number.isNaN(value)) {
    return null;
  }
  return `$${value.toFixed(digits)}`;
}

function pricingText(row, satsToDisplay) {
  if (typeof row.input_usd_per_mtok === 'number' && typeof row.output_usd_per_mtok === 'number') {
    return `$${row.input_usd_per_mtok.toFixed(2)} in / $${row.output_usd_per_mtok.toFixed(2)} out per 1M tokens`;
  }
  if (typeof row.usd_per_mchar === 'number') {
    return `$${row.usd_per_mchar.toFixed(2)} per 1M characters`;
  }
  if (typeof row.usd_per_minute === 'number') {
    return `$${row.usd_per_minute.toFixed(3)} per audio minute (estimated)`;
  }
  if (typeof row.usd_per_second === 'number') {
    return `$${row.usd_per_second.toFixed(2)} per second`;
  }
  if (typeof row.price_min_usd === 'number' && typeof row.price_max_usd === 'number') {
    if (row.price_min_usd === row.price_max_usd) {
      return `${formatUsd(row.price_min_usd, 3)} per image`;
    }
    return `${formatUsd(row.price_min_usd, 3)}-${formatUsd(row.price_max_usd, 3)} per image`;
  }
  if (typeof row.price_usd === 'number') {
    const sats = typeof row.price_sats === 'number' ? ` (${row.price_sats} sats)` : '';
    return `${formatUsd(row.price_usd)} per request${sats}`;
  }
  if (typeof row.price_sats === 'number') {
    const usd = satsToDisplay ? satsToDisplay(row.price_sats) : null;
    return usd ? `${usd} (${row.price_sats} sats)` : `${row.price_sats} sats`;
  }
  return row.pricing_summary || '-';
}

export default function Catalog() {
  const { catalog, loading, error, satsToDisplay } = useCatalog();
  const rows = catalog?.models || [];

  return (
    <div className="flex flex-col gap-5">
      <Helmet>
        <title>API Catalog | 402ai.net</title>
        <meta name="description" content="Live USD-native API pricing for the unified 402ai OpenAI-compatible endpoint." />
        <link rel="canonical" href="https://402ai.net/catalog" />
        <meta property="og:title" content="API Catalog | 402ai.net" />
        <meta property="og:description" content="Live USD-native API pricing for the unified 402ai endpoint." />
        <meta property="og:url" content="https://402ai.net/catalog" />
        <meta property="og:image" content="https://402ai.net/og-image.png" />
        <meta name="twitter:card" content="summary_large_image" />
        <meta name="twitter:title" content="API Catalog | 402ai.net" />
        <meta name="twitter:description" content="Live USD-native API pricing for the unified 402ai endpoint." />
        <meta name="twitter:image" content="https://402ai.net/og-image.png" />
      </Helmet>

      <div className="page-header">
        <h1>API Catalog</h1>
        <p>One OpenAI-compatible base URL: <span className="inline-code">https://402ai.net/api/v1</span>.</p>
      </div>

      <section className="section">
        <h2 className="section-title">SDK Quick Use</h2>
        <p className="section-intro">
          Every model below is accessed through the same <span className="inline-code">/api/v1</span> surface.
        </p>
        <CodeTabs tabs={SDK_QUICK_TABS} />
      </section>

      <section className="section">
        <div className="flex flex-wrap items-baseline gap-3 mb-3">
          <h2 className="section-title mb-0">Models</h2>
          {typeof catalog?.btc_usd === 'number' ? (
            <>
              <span className="sats-value">
                BTC/USD ${catalog.btc_usd.toLocaleString(undefined, { maximumFractionDigits: 2 })}
              </span>
              <span className="text-sm" style={{ color: 'var(--muted)' }}>{formatUpdated(catalog?.btc_usd_updated_at)}</span>
            </>
          ) : (
            <span className="text-sm" style={{ color: 'var(--muted)' }}>BTC/USD unavailable. USD catalog still shown.</span>
          )}
        </div>
        <p className="section-intro">
          Prices are accounting-native USD rates. All paid endpoints can start with an L402 challenge when called without a token. Variable-cost L402 calls settle against a conservative estimate; token-backed variable-cost calls reconcile against actual usage.
        </p>

        {loading ? <div className="status-note">Loading...</div> : null}
        {error ? <div className="status-note">Failed to load catalog.</div> : null}

        {!loading && !error ? (
          <div className="model-table-wrap">
            <table className="model-table">
              <thead>
                <tr>
                  <th>Model</th>
                  <th>Route</th>
                  <th>Pricing</th>
                  <th>Settlement</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={`${row.route}-${row.model}-${row.api_name}`}>
                    <td>{row.model}</td>
                    <td>
                      <div className="endpoint-path">{row.route}</div>
                      <div style={{ color: 'var(--muted)', fontSize: '0.82rem', marginTop: '0.15rem' }}>
                        {row.description}
                      </div>
                    </td>
                    <td>
                      <span className="usd-value">{pricingText(row, satsToDisplay)}</span>
                    </td>
                    <td>{row.settlement_mode}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>
    </div>
  );
}
