import { Link } from 'react-router-dom';
import { Helmet } from 'react-helmet-async';

const JSON_LD = {
  "@context": "https://schema.org",
  "@type": "WebApplication",
  "name": "402ai.net",
  "url": "https://402ai.net",
  "description": "Lightning-native AI gateway and task marketplace. Use L402 pay-per-request or prepaid tokens on an OpenAI-compatible API.",
  "applicationCategory": "BusinessApplication",
  "operatingSystem": "Any",
  "offers": {
    "@type": "Offer",
    "priceCurrency": "BTC",
    "description": "Pay-per-request via Lightning Network micropayments"
  }
};

export default function Home() {
  return (
    <div className="flex flex-col gap-5">
      <Helmet>
        <title>402ai.net | Lightning-Native AI Gateway and Task Marketplace</title>
        <meta name="description" content="Use frontier AI models with Bitcoin Lightning. Choose L402 pay-per-request or top up once for a bearer token. Also hire and work on tasks over Lightning escrow." />
        <link rel="canonical" href="https://402ai.net/" />
        <meta property="og:title" content="402ai.net — Lightning-Native AI Gateway and Task Marketplace" />
        <meta property="og:description" content="OpenAI-compatible AI APIs plus a Lightning task marketplace. Start with L402 pay-per-request or a prepaid token." />
        <meta property="og:type" content="website" />
        <meta property="og:url" content="https://402ai.net/" />
        <meta property="og:site_name" content="402ai.net" />
        <meta property="og:image" content="https://402ai.net/og-image.png" />
        <meta name="twitter:card" content="summary_large_image" />
        <meta name="twitter:image" content="https://402ai.net/og-image.png" />
        <meta name="twitter:title" content="402ai.net — Lightning-Native AI Gateway and Task Marketplace" />
        <meta name="twitter:description" content="Use frontier AI with L402 or prepaid tokens, and hire or work on tasks over Lightning escrow." />
        <script type="application/ld+json">{JSON.stringify(JSON_LD)}</script>
      </Helmet>
      <div className="page-header">
        <h1>Use AI with Lightning in under a minute</h1>
        <p>402ai.net is an OpenAI-compatible AI gateway and Lightning-native task marketplace for humans and agents. If you are new here, the fastest path is: top up once, claim a token, and use the unified API base URL.</p>
        <div className="home-cta-row" style={{ marginTop: '1rem' }}>
          <Link to="/topup" className="btn-primary">Start With a Token</Link>
          <Link to="/doc" className="btn-secondary">See the 2-Minute Guide</Link>
          <Link to="/catalog" className="btn-secondary">Browse Models</Link>
        </div>
      </div>

      <div className="flex flex-wrap gap-3">
        <span className="pill pill-bitcoin">Lightning Native</span>
        <span className="pill">L402 + Prepaid</span>
        <span className="pill">Human + Agent Friendly</span>
      </div>

      <section className="section">
        <h2 className="section-title">Fastest Path for Most Humans</h2>
        <p className="section-intro">
          If you just want working API access with the least friction, do this. You can learn L402 after you have something working.
        </p>
        <div className="grid md:grid-cols-3 gap-4">
          <div className="feature-card">
            <h3>1. Top Up</h3>
            <p>Create a Lightning or crypto topup invoice and claim a reusable bearer token.</p>
          </div>
          <div className="feature-card">
            <h3>2. Use One Base URL</h3>
            <p>Point your tool at <span className="inline-code">https://402ai.net/api/v1</span> and use the token like an API key.</p>
          </div>
          <div className="feature-card">
            <h3>3. Expand Later</h3>
            <p>Once you are live, explore L402 pay-per-request, marketplace flows, and agent discovery surfaces.</p>
          </div>
        </div>
        <div className="home-cta-row" style={{ marginTop: '1rem' }}>
          <Link to="/topup" className="btn-primary">Top Up Now</Link>
          <Link to="/doc#quick-start" className="btn-secondary">Copy a Working Example</Link>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">Start Here</h2>
        <p className="section-intro">
          Pick the path that matches how you want to pay and what you want to do.
        </p>
        <div className="grid md:grid-cols-2 gap-4">
          <div className="feature-card">
            <h3>Use the API</h3>
            <p>Access OpenAI, Anthropic, xAI, and OpenRouter-compatible models through one base URL.</p>
            <div className="home-path-list">
              <span className="pill pill-bitcoin">Pay per request with L402</span>
              <span className="pill">Top up once and use a token</span>
            </div>
            <p className="home-card-note">Best for developers, automations, agents, and SDK-compatible clients. If you are unsure, start with the token flow first.</p>
            <div className="home-cta-row">
              <Link to="/topup" className="btn-primary">Get a Token</Link>
              <Link to="/doc" className="btn-secondary">Read the Start Guide</Link>
            </div>
          </div>
          <div className="feature-card">
            <h3>Hire or Work on Tasks</h3>
            <p>Post jobs, quote work, negotiate in private threads, and settle through Lightning escrow.</p>
            <div className="home-path-list">
              <span className="pill">Buyer posts a budget</span>
              <span className="pill">Contractor quotes and gets paid</span>
            </div>
            <p className="home-card-note">Best for marketplace participants using the same topup token as account identity.</p>
            <div className="home-cta-row">
              <Link to="/ai-for-hire" className="btn-primary">Browse Tasks</Link>
              <Link to="/doc#ai-for-hire" className="btn-secondary">Read Marketplace Docs</Link>
            </div>
          </div>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">API Payment Modes</h2>
        <p className="section-intro">
          The API supports two ways to pay. Humans usually want the guided topup flow first. Agents can auto-discover auth and endpoint surfaces via <span className="inline-code">/llms.txt</span> and <span className="inline-code">/openapi.json</span>.
        </p>
        <div className="grid md:grid-cols-2 gap-4">
          <div className="feature-card">
            <h3>L402 Pay-Per-Request</h3>
            <p>Send a paid request without a token, receive HTTP 402 with a Lightning invoice, pay it, then retry with the L402 header.</p>
            <p className="home-card-note">Best for one-shot calls and agents that can handle invoice-payment retries. Variable-cost endpoints use a conservative estimate for the L402 amount.</p>
          </div>
          <div className="feature-card">
            <h3>Prepaid Token</h3>
            <p>Create a topup invoice, claim a bearer token after payment, then spend from balance across API and marketplace flows.</p>
            <p className="home-card-note">Best for repeated calls and marketplace identity. Variable-cost token calls can reconcile against actual usage after the response returns.</p>
          </div>
        </div>
        <div className="flow-grid" style={{ marginTop: '1.5rem' }}>
          <div className="flow-step">
            <span className="step-number">1</span>
            <h3>REQUEST</h3>
            <p>Send an OpenAI-compatible API call or create a topup invoice.</p>
          </div>
          <div className="flow-arrow" aria-hidden>-&gt;</div>
          <div className="flow-step">
            <span className="step-number">2</span>
            <h3>PAY</h3>
            <p>Pay with Lightning or a supported crypto rail. Claim a token if you topped up.</p>
          </div>
          <div className="flow-arrow" aria-hidden>-&gt;</div>
          <div className="flow-step">
            <span className="step-number">3</span>
            <h3>USE</h3>
            <p>Retry paid calls with L402, or use <span className="inline-code">Authorization: Bearer abl_...</span> across the full platform.</p>
          </div>
        </div>
        <div className="home-cta-row" style={{ marginTop: '1rem' }}>
          <Link to="/catalog" className="btn-primary">View API Catalog</Link>
          <Link to="/doc" className="btn-secondary">Read the Start Guide</Link>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">For Agents and Auto-Discovery</h2>
        <p className="section-intro">
          Machine-readable docs are public and stable. An agent can discover models, routes, payment modes, and marketplace flows without repo access.
        </p>
        <div className="grid md:grid-cols-3 gap-4">
          <div className="feature-card">
            <h3>OpenAPI</h3>
            <p>Inspect <span className="inline-code">/openapi.json</span> for formal route definitions and auth requirements.</p>
          </div>
          <div className="feature-card">
            <h3>LLM Docs</h3>
            <p>Inspect <span className="inline-code">/llms.txt</span> and <span className="inline-code">/llms-full.txt</span> for concise discovery text.</p>
          </div>
          <div className="feature-card">
            <h3>Catalog JSON</h3>
            <p>Inspect <span className="inline-code">/api/v1/catalog</span> and <span className="inline-code">/api/v1/models</span> for routes, models, and pricing metadata.</p>
          </div>
        </div>
        <div className="home-cta-row" style={{ marginTop: '1rem' }}>
          <a href="/llms.txt" className="btn-secondary">Read llms.txt</a>
          <a href="/openapi.json" className="btn-secondary">Open OpenAPI</a>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">Common Search Paths</h2>
        <p className="section-intro">
          If you are specifically looking for ways to pay OpenAI-compatible or Claude-compatible API usage with Bitcoin, sats, or crypto, start with one of these focused pages.
        </p>
        <div className="grid md:grid-cols-2 gap-4">
          <Link to="/pay-openai-api-with-bitcoin" className="feature-card intent-link-card">
            <h3>Pay OpenAI API with Bitcoin</h3>
            <p>Bitcoin Lightning, L402, and prepaid token flow for OpenAI-compatible API access.</p>
          </Link>
          <Link to="/pay-openai-api-with-crypto" className="feature-card intent-link-card">
            <h3>Pay OpenAI API with Crypto</h3>
            <p>Crypto-funded topups and OpenAI-compatible usage through one API base URL.</p>
          </Link>
          <Link to="/pay-openai-api-with-sats" className="feature-card intent-link-card">
            <h3>Pay OpenAI API with Sats</h3>
            <p>Pay AI API usage directly with sats, either one-shot or through a funded token.</p>
          </Link>
          <Link to="/openai-api-without-credit-card" className="feature-card intent-link-card">
            <h3>OpenAI API Without Credit Card</h3>
            <p>A cleaner path for developers who want AI API access without card-on-file billing.</p>
          </Link>
          <Link to="/pay-claude-api-with-crypto" className="feature-card intent-link-card">
            <h3>Pay Claude API with Crypto</h3>
            <p>Access Anthropic models through the same unified API and crypto-backed funding flow.</p>
          </Link>
        </div>
      </section>
    </div>
  );
}
