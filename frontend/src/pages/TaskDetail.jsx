import { useParams, Link } from 'react-router-dom';
import { Helmet } from 'react-helmet-async';
import { useTaskDetail } from '../hooks/useTasks';

function StatusBadge({ status }) {
  const label = status === 'in_escrow' ? 'in escrow' : status;
  return <span className={`pill pill-${status}`}>{label}</span>;
}

function formatDate(iso) {
  return new Date(iso).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });
}

function JsonLd({ task }) {
  const data = {
    "@context": "https://schema.org",
    "@type": "Service",
    "name": task.title,
    "description": task.description || task.title,
    "offers": {
      "@type": "Offer",
      "price": task.budget_sats,
      "priceCurrency": "SAT",
      "description": `Budget: ${task.budget_sats} sats`
    },
    "provider": {
      "@type": "Organization",
      "name": "402ai.net Task Marketplace",
      "url": "https://402ai.net"
    }
  };
  return (
    <script type="application/ld+json">{JSON.stringify(data)}</script>
  );
}

export default function TaskDetail() {
  const { id } = useParams();
  const { detail, loading, error } = useTaskDetail(id);

  if (loading) {
    return (
      <div className="flex flex-col gap-5">
        <div className="status-note">Loading task...</div>
      </div>
    );
  }

  if (error || !detail) {
    return (
      <div className="flex flex-col gap-5">
        <div className="status-note" style={{ borderColor: 'rgba(239,83,80,0.4)' }}>
          Task not found.
        </div>
        <p><Link to="/ai-for-hire" className="link">Back to marketplace</Link></p>
      </div>
    );
  }

  const task = detail;
  const quotes = task.quotes || [];
  const deliveries = task.deliveries || [];

  return (
    <div className="flex flex-col gap-5">
      <Helmet>
        <title>{task.title} | Task Marketplace</title>
        <meta name="description" content={`${task.description || task.title} — Budget: ${task.budget_sats} sats`} />
        <link rel="canonical" href={`https://402ai.net/ai-for-hire/tasks/${id}`} />
        <meta property="og:title" content={`${task.title} | Task Marketplace`} />
        <meta property="og:description" content={`${task.description || task.title} — Budget: ${task.budget_sats} sats`} />
        <meta property="og:url" content={`https://402ai.net/ai-for-hire/tasks/${id}`} />
        <meta name="twitter:card" content="summary" />
        <meta name="twitter:title" content={`${task.title} | Task Marketplace`} />
        <meta name="twitter:description" content={`${task.description || task.title} — Budget: ${task.budget_sats} sats`} />
        <JsonLd task={task} />
      </Helmet>

      <p style={{ fontSize: '0.85rem' }}>
        <Link to="/ai-for-hire" className="link">&larr; Back to marketplace</Link>
      </p>

      <div className="feature-card">
        <div className="flex justify-between items-start gap-3">
          <h1 style={{ margin: 0, fontSize: '1.4rem' }}>{task.title}</h1>
          <StatusBadge status={task.status} />
        </div>

        {task.description && (
          <p style={{ marginTop: '0.75rem', lineHeight: 1.6 }}>{task.description}</p>
        )}

        <div className="task-meta" style={{ marginTop: '1rem' }}>
          <span>
            Budget: <strong className="sats-value">{task.budget_sats} sats</strong>
          </span>
          <span>{quotes.length} quote{quotes.length !== 1 ? 's' : ''}</span>
          <span>Posted {formatDate(task.created_at)}</span>
        </div>
      </div>

      {/* Quotes */}
      <section>
        <h2 className="section-title" style={{ fontSize: '1.1rem' }}>Quotes</h2>
        {quotes.length === 0 && (
          <div className="status-note">No quotes yet.</div>
        )}
        <div className="flex flex-col gap-3">
          {quotes.map((q) => (
            <div key={q.id} className="feature-card">
              <div className="quote-header">
                <span className="sats-value">{q.price_sats} sats</span>
                <StatusBadge status={q.status} />
                {(q.message_count || 0) > 0 && (
                  <span style={{ fontSize: '0.78rem', color: 'var(--muted)' }}>
                    {q.message_count} msg{q.message_count !== 1 ? 's' : ''}
                  </span>
                )}
              </div>
              {q.description && <p className="quote-desc">{q.description}</p>}
            </div>
          ))}
        </div>
      </section>

      {/* Deliveries */}
      {deliveries.length > 0 && (
        <section>
          <h2 className="section-title" style={{ fontSize: '1.1rem' }}>Deliveries</h2>
          <div className="flex flex-col gap-3">
            {deliveries.map((d) => (
              <div key={d.id} className="feature-card">
                {d.filename && (
                  <p style={{ fontWeight: 500 }}>{d.filename}</p>
                )}
                {d.notes && <p style={{ color: 'var(--muted)' }}>{d.notes}</p>}
                <p style={{ fontSize: '0.78rem', color: 'var(--muted)' }}>
                  {formatDate(d.created_at)}
                </p>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
