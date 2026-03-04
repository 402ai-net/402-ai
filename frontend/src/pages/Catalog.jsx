import { Helmet } from 'react-helmet-async';
import CodeTabs from '../components/CodeTabs';
import Collapsible from '../components/Collapsible';
import ModelTable from '../components/ModelTable';
import { useCatalog } from '../hooks/useCatalog';
import { generateSnippets } from '../utils/snippets';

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

function endpointPath(apiName, endpointPathValue) {
  const path = endpointPathValue || '';
  if (path.startsWith('/')) {
    return `/${apiName}${path}`;
  }
  return `/${apiName}/${path}`;
}

function flatPriceText(endpoint, satsToDisplay) {
  const sats = Number(endpoint?.price_sats || 0);
  const usd = satsToDisplay ? satsToDisplay(sats) : null;
  return usd ? `${sats} sats ${usd}` : `${sats} sats`;
}

export default function Catalog() {
  const { catalog, loading, error, satsToDisplay } = useCatalog();

  return (
    <div className="flex flex-col gap-5">
      <Helmet>
        <title>API Catalog | AI for Hire</title>
        <meta name="description" content="Live API pricing in sats. Access OpenAI, Anthropic, and OpenRouter models — pay per request with Bitcoin Lightning." />
        <link rel="canonical" href="https://402ai.net/catalog" />
        <meta property="og:title" content="API Catalog | AI for Hire" />
        <meta property="og:description" content="Live API pricing in sats. Pay-per-request AI models over Lightning." />
        <meta property="og:url" content="https://402ai.net/catalog" />
        <meta property="og:image" content="https://402ai.net/og-image.png" />
        <meta name="twitter:card" content="summary_large_image" />
        <meta name="twitter:title" content="API Catalog | AI for Hire" />
        <meta name="twitter:description" content="Live API pricing in sats. Pay-per-request AI models over Lightning." />
        <meta name="twitter:image" content="https://402ai.net/og-image.png" />
      </Helmet>
      <div className="page-header">
        <h1>API Catalog</h1>
        <p>Live pricing in sats. USD estimates at current BTC rate.</p>
      </div>

      <section className="section">
        <div className="flex flex-wrap items-baseline gap-3 mb-3">
          <h2 className="section-title mb-0">Endpoints</h2>
          {typeof catalog?.btc_usd === 'number' ? (
            <>
              <span className="sats-value">
                BTC/USD ${catalog.btc_usd.toLocaleString(undefined, { maximumFractionDigits: 2 })}
              </span>
              <span className="text-sm" style={{ color: 'var(--muted)' }}>{formatUpdated(catalog?.btc_usd_updated_at)}</span>
            </>
          ) : (
            <span className="text-sm" style={{ color: 'var(--muted)' }}>BTC/USD unavailable. Sats are source of truth.</span>
          )}
        </div>

        {loading ? <div className="status-note">Loading...</div> : null}
        {error ? <div className="status-note">Failed to load catalog.</div> : null}

        {!loading && !error ? (
          <div className="grid gap-4">
            {Object.entries(catalog?.apis || {}).map(([apiName, api]) => (
              <article key={apiName} className="api-card">
                <h3>{api?.name || apiName}</h3>
                <span className="api-badge">{apiName}</span>

                <div className="grid gap-3 mt-3">
                  {(api?.endpoints || []).map((endpoint, index) => {
                    const snippets = endpoint.example
                      ? generateSnippets(apiName, endpoint.path, endpoint.example)
                      : null;

                    return (
                      <section key={`${endpoint.path}-${index}`} className="endpoint-card">
                        <div className="flex flex-wrap items-center gap-2 mb-1">
                          <span className="method-tag">{(endpoint.method || 'POST').toUpperCase()}</span>
                          <span className="endpoint-path">{endpointPath(apiName, endpoint.path)}</span>
                        </div>

                        {endpoint.description ? <p className="text-sm mb-2" style={{ color: 'var(--muted)' }}>{endpoint.description}</p> : null}

                        {endpoint.price_type === 'per_model' ? (
                          <Collapsible title="Model Pricing" defaultOpen={false}>
                            <ModelTable endpoint={endpoint} satsToDisplay={satsToDisplay} />
                          </Collapsible>
                        ) : (
                          <div className="flat-price">{flatPriceText(endpoint, satsToDisplay)}</div>
                        )}

                        <div className="mt-3">
                          <Collapsible title="Code Examples" defaultOpen={false}>
                            {snippets ? (
                              <CodeTabs
                                tabs={[
                                  { label: 'curl', language: 'curl', code: snippets.curl },
                                  { label: 'python', language: 'python', code: snippets.python },
                                  { label: 'javascript', language: 'javascript', code: snippets.javascript },
                                ]}
                              />
                            ) : (
                              <div className="status-note">No endpoint example is configured.</div>
                            )}
                          </Collapsible>
                        </div>
                      </section>
                    );
                  })}
                </div>
              </article>
            ))}
          </div>
        ) : null}
      </section>
    </div>
  );
}
