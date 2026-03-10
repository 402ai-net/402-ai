import { Helmet } from 'react-helmet-async';
import { Link } from 'react-router-dom';

const PAGES = {
  '/pay-openai-api-with-bitcoin': {
    title: 'Pay OpenAI API with Bitcoin | 402ai.net',
    description: 'Pay OpenAI API with Bitcoin over Lightning. 402ai.net lets you pay per request with L402 or top up a prepaid token with sats or crypto.',
    h1: 'Pay OpenAI API with Bitcoin',
    intro: '402ai.net lets you pay for OpenAI-compatible API calls with Bitcoin over the Lightning Network. Use L402 for pay-per-request calls, or top up once and reuse a prepaid token.',
    whyTitle: 'Why use this instead of card billing?',
    whyText: 'If you already hold Bitcoin and want API access without card onboarding, regional billing friction, or a separate prepaid card workflow, this is the cleaner path.',
    bullets: [
      'Use Lightning sats instead of a card-on-file billing account.',
      'Call OpenAI-compatible routes through one base URL: https://402ai.net/api/v1.',
      'Choose between one-shot L402 payments or a reusable prepaid token.',
    ],
    audience: 'Best for Lightning users, agents, and developers who already operate in sats.',
    primaryCta: 'Pay with Bitcoin',
  },
  '/pay-openai-api-with-crypto': {
    title: 'Pay OpenAI API with Crypto | 402ai.net',
    description: 'Pay OpenAI API with crypto through 402ai.net. Fund usage with Lightning or supported crypto topups, then use one OpenAI-compatible API base URL.',
    h1: 'Pay OpenAI API with Crypto',
    intro: 'If you want to pay OpenAI API usage with crypto instead of a credit card, 402ai.net gives you a Lightning-native path plus crypto topups that settle into a reusable API token.',
    whyTitle: 'Why this page exists',
    whyText: 'Most AI API billing assumes a card-first account model. 402ai.net gives you a crypto-funded path that still works with standard OpenAI-compatible SDKs and tools.',
    bullets: [
      'Top up with Lightning or supported crypto rails, then claim a bearer token.',
      'Use that token with OpenAI SDKs, Curl, Aider, Cursor, and other OpenAI-compatible tools.',
      'For one-shot requests, paid endpoints can also start with an L402 challenge.',
    ],
    audience: 'Best for developers who hold crypto but still want standard API ergonomics.',
    primaryCta: 'Fund with Crypto',
  },
  '/pay-openai-api-with-sats': {
    title: 'Pay OpenAI API with Sats | 402ai.net',
    description: 'Pay OpenAI API with sats. 402ai.net supports Lightning-native AI usage with L402 and prepaid tokens on an OpenAI-compatible API.',
    h1: 'Pay OpenAI API with Sats',
    intro: '402ai.net is built for paying AI API usage with sats. You can pay per request with Lightning invoices and L402, or keep a sats-funded bearer token for repeated calls.',
    whyTitle: 'What makes this useful',
    whyText: 'If you think in sats and want a native sats-to-AI path, this keeps payment, retries, and balance management aligned with how Lightning users already work.',
    bullets: [
      'Use sats directly for OpenAI-compatible API access.',
      'Keep exact payment semantics visible through 402 responses, token balances, and catalog pricing.',
      'Works for humans and agents that need machine-readable discovery.',
    ],
    audience: 'Best for builders who want sats-denominated usage and minimal billing abstraction.',
    primaryCta: 'Start with Sats',
  },
  '/openai-api-without-credit-card': {
    title: 'OpenAI API Without Credit Card | 402ai.net',
    description: 'Use an OpenAI-compatible API without a credit card. 402ai.net accepts Lightning and crypto-backed topups, with L402 support for paid requests.',
    h1: 'Use OpenAI API Without a Credit Card',
    intro: 'If you need OpenAI-compatible API access without putting a credit card on file, 402ai.net gives you a Lightning-native payment path plus prepaid token funding via crypto topups.',
    whyTitle: 'Why this converts better than workarounds',
    whyText: 'Instead of creating a disposable card flow or forcing an invoicing workaround, you can fund directly through Lightning or crypto and still use the normal OpenAI-compatible API shape.',
    bullets: [
      'No card-on-file billing is required for the gateway itself.',
      'Use L402 when you want request-by-request settlement.',
      'Use a prepaid token when you want lower-latency funded usage and marketplace identity.',
    ],
    audience: 'Best for users blocked by card requirements, billing region issues, or procurement friction.',
    primaryCta: 'Use Without Card Billing',
  },
  '/pay-claude-api-with-crypto': {
    title: 'Pay Claude API with Crypto | 402ai.net',
    description: 'Pay Claude API with crypto through 402ai.net. Access Anthropic models from one OpenAI-compatible base URL funded by Lightning or crypto topups.',
    h1: 'Pay Claude API with Crypto',
    intro: '402ai.net routes Anthropic models through the same OpenAI-compatible API surface, so you can pay Claude API usage with Lightning or crypto-backed prepaid funding.',
    whyTitle: 'Why this matters for Anthropic users',
    whyText: 'If your actual need is Claude access, you should not have to give up standard SDK compatibility or fall back to manual account juggling just to pay with crypto.',
    bullets: [
      'Access Claude models through the unified /api/v1 endpoint.',
      'Fund access with Lightning sats or supported crypto topups.',
      'Use the same token across API usage and the task marketplace.',
    ],
    audience: 'Best for Anthropic users who want crypto funding with OpenAI-compatible client tooling.',
    primaryCta: 'Pay Claude with Crypto',
  },
};

const RELATED_LINKS = [
  { to: '/pay-openai-api-with-bitcoin', label: 'Pay OpenAI API with Bitcoin' },
  { to: '/pay-openai-api-with-crypto', label: 'Pay OpenAI API with Crypto' },
  { to: '/pay-openai-api-with-sats', label: 'Pay OpenAI API with Sats' },
  { to: '/openai-api-without-credit-card', label: 'OpenAI API Without Credit Card' },
  { to: '/pay-claude-api-with-crypto', label: 'Pay Claude API with Crypto' },
];

export default function IntentPage({ path }) {
  const page = PAGES[path];
  if (!page) return null;

  return (
    <div className="flex flex-col gap-5">
      <Helmet>
        <title>{page.title}</title>
        <meta name="description" content={page.description} />
        <link rel="canonical" href={`https://402ai.net${path}`} />
        <meta property="og:title" content={page.title} />
        <meta property="og:description" content={page.description} />
        <meta property="og:url" content={`https://402ai.net${path}`} />
        <meta property="og:image" content="https://402ai.net/og-image.png" />
        <meta name="twitter:card" content="summary_large_image" />
        <meta name="twitter:image" content="https://402ai.net/og-image.png" />
        <meta name="twitter:title" content={page.title} />
        <meta name="twitter:description" content={page.description} />
      </Helmet>

      <div className="page-header">
        <h1>{page.h1}</h1>
        <p>{page.intro}</p>
      </div>

      <section className="section" style={{ marginTop: 0 }}>
        <div className="feature-card">
          <h2 className="section-title" style={{ fontSize: '1.1rem', marginBottom: '0.5rem' }}>{page.whyTitle}</h2>
          <p style={{ marginBottom: '1rem' }}>{page.whyText}</p>
          <ul className="doc-checklist" style={{ marginTop: 0 }}>
            {page.bullets.map((bullet) => (
              <li key={bullet}>{bullet}</li>
            ))}
          </ul>
          <p style={{ marginTop: '1rem' }}>{page.audience}</p>
          <div className="home-cta-row">
            <Link to="/topup" className="btn-primary">{page.primaryCta}</Link>
            <Link to="/doc" className="btn-secondary">Read the Start Guide</Link>
            <Link to="/catalog" className="btn-secondary">View API Catalog</Link>
          </div>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">How It Works</h2>
        <div className="grid md:grid-cols-3 gap-4">
          <div className="feature-card">
            <h3>1. Choose Payment Mode</h3>
            <p>Use L402 if you want request-by-request settlement, or top up once if you want a reusable token for SDKs, agents, and repeated calls.</p>
          </div>
          <div className="feature-card">
            <h3>2. Use One Base URL</h3>
            <p>Send requests to <span className="inline-code">https://402ai.net/api/v1</span> from OpenAI-compatible tools like Curl, Python, Node, Aider, Cursor, and Claude Code integrations.</p>
          </div>
          <div className="feature-card">
            <h3>3. Keep It Machine-Readable</h3>
            <p>Agents can discover routes, models, and payment modes through <span className="inline-code">/llms.txt</span>, <span className="inline-code">/openapi.json</span>, and <span className="inline-code">/api/v1/catalog</span>.</p>
          </div>
        </div>
      </section>

      <section className="section">
        <h2 className="section-title">Related Pages</h2>
        <div className="grid md:grid-cols-2 gap-4">
          {RELATED_LINKS.filter((link) => link.to !== path).map((link) => (
            <Link key={link.to} to={link.to} className="feature-card intent-link-card">
              <h3>{link.label}</h3>
              <p>Open the dedicated page for this use case.</p>
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}
