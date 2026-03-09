import { useState, useEffect, useCallback } from 'react';
import { useParams, Link } from 'react-router-dom';
import { Helmet } from 'react-helmet-async';
import { useTaskDetail } from '../hooks/useTasks';
import PaymentModal from '../components/PaymentModal';

const TOKEN_KEY = 'abl_token';

function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

function authHeaders() {
  const token = getToken();
  const h = { 'Content-Type': 'application/json' };
  if (token) h['X-Token'] = token;
  return h;
}

function StatusBadge({ status }) {
  const label = status === 'in_escrow' ? 'in escrow' : status;
  return <span className={`pill pill-${status}`}>{label}</span>;
}

function formatDate(iso) {
  return new Date(iso).toLocaleDateString('en-US', {
    month: 'short', day: 'numeric', year: 'numeric',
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
      "name": "AI for Hire",
      "url": "https://402ai.net"
    }
  };
  return <script type="application/ld+json">{JSON.stringify(data)}</script>;
}

/* ── Message Thread ───────────────────────────────────── */

function MessageThread({ taskId, quoteId, isOwner }) {
  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(true);
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);

  const fetchMessages = useCallback(async () => {
    try {
      const res = await fetch(
        `/api/v1/ai-for-hire/tasks/${taskId}/quotes/${quoteId}/messages`,
        { headers: authHeaders() }
      );
      if (res.ok) {
        const data = await res.json();
        setMessages(data.messages || []);
      }
    } catch { /* ignore */ }
    setLoading(false);
  }, [taskId, quoteId]);

  useEffect(() => { fetchMessages(); }, [fetchMessages]);

  async function sendMessage(e) {
    e.preventDefault();
    if (!text.trim() || sending) return;
    setSending(true);
    try {
      const res = await fetch(
        `/api/v1/ai-for-hire/tasks/${taskId}/quotes/${quoteId}/messages`,
        { method: 'POST', headers: authHeaders(), body: JSON.stringify({ message: text.trim() }) }
      );
      if (res.ok) {
        setText('');
        fetchMessages();
      }
    } catch { /* ignore */ }
    setSending(false);
  }

  return (
    <div style={{ marginTop: '0.75rem', paddingLeft: '0.75rem', borderLeft: '2px solid var(--border)' }}>
      <strong style={{ fontSize: '0.8rem' }}>Messages</strong>
      {loading && <p style={{ fontSize: '0.78rem', color: 'var(--muted)' }}>Loading...</p>}
      {!loading && messages.length === 0 && (
        <p style={{ fontSize: '0.78rem', color: 'var(--muted)', margin: '0.25rem 0' }}>No messages yet.</p>
      )}
      {messages.map((m, i) => (
        <div key={i} style={{ fontSize: '0.82rem', margin: '0.4rem 0', padding: '0.4rem', background: 'var(--bg-card)', borderRadius: '4px' }}>
          <span style={{ color: 'var(--muted)', fontSize: '0.72rem' }}>
            {m.sender_role || 'user'} · {new Date(m.created_at).toLocaleTimeString()}
          </span>
          <p style={{ margin: '0.2rem 0 0' }}>{m.message}</p>
        </div>
      ))}
      {isOwner && (
        <form onSubmit={sendMessage} className="flex gap-2" style={{ marginTop: '0.5rem' }}>
          <input
            type="text"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Send a message..."
            className="form-input"
            style={{ flex: 1, fontSize: '0.82rem' }}
          />
          <button type="submit" className="btn-secondary" disabled={sending} style={{ fontSize: '0.78rem' }}>
            Send
          </button>
        </form>
      )}
    </div>
  );
}

/* ── Quote Card with owner actions ────────────────────── */

function QuoteCard({ quote, taskId, isOwner, taskStatus, onAction }) {
  const [expanded, setExpanded] = useState(false);
  const [accepting, setAccepting] = useState(false);
  const [payment, setPayment] = useState(null);
  const [error, setError] = useState('');

  const canAccept = isOwner && taskStatus === 'open' && quote.status === 'pending';

  async function acceptQuote() {
    setAccepting(true);
    setError('');
    try {
      const res = await fetch(
        `/api/v1/ai-for-hire/tasks/${taskId}/quotes/${quote.id}/accept`,
        { method: 'POST', headers: authHeaders() }
      );
      if (res.ok) {
        onAction();
        return;
      }
      if (res.status === 402) {
        const data = await res.json();
        setPayment({
          invoice: data.invoice,
          paymentHash: data.payment_hash,
          amountSats: data.amount_sats,
        });
        setAccepting(false);
        return;
      }
      const data = await res.json();
      setError(data.error?.message || 'Failed to accept quote');
    } catch {
      setError('Network error');
    }
    setAccepting(false);
  }

  function handlePaid() {
    setPayment(null);
    acceptQuote(); // retry after payment
  }

  return (
    <div className="feature-card">
      <div className="quote-header" style={{ cursor: 'pointer' }} onClick={() => setExpanded(!expanded)}>
        <span className="sats-value">{quote.price_sats} sats</span>
        <StatusBadge status={quote.status} />
        {(quote.message_count || 0) > 0 && (
          <span style={{ fontSize: '0.78rem', color: 'var(--muted)' }}>
            {quote.message_count} msg{quote.message_count !== 1 ? 's' : ''}
          </span>
        )}
        <span style={{ fontSize: '0.72rem', color: 'var(--muted)', marginLeft: 'auto' }}>
          {expanded ? '▾' : '▸'}
        </span>
      </div>
      {quote.description && <p className="quote-desc">{quote.description}</p>}

      {canAccept && (
        <div style={{ marginTop: '0.5rem' }}>
          <button
            className="btn-primary"
            onClick={acceptQuote}
            disabled={accepting}
            style={{ fontSize: '0.8rem' }}
          >
            {accepting ? 'Accepting...' : `Accept & Escrow ${quote.price_sats} sats`}
          </button>
          {error && <p style={{ color: 'var(--error)', fontSize: '0.8rem', marginTop: '0.25rem' }}>{error}</p>}
        </div>
      )}

      {expanded && <MessageThread taskId={taskId} quoteId={quote.id} isOwner={isOwner} />}

      {payment && (
        <PaymentModal
          invoice={payment.invoice}
          paymentHash={payment.paymentHash}
          amountSats={payment.amountSats}
          onPaid={handlePaid}
          onCancel={() => setPayment(null)}
        />
      )}
    </div>
  );
}

/* ── Main Page ─────────────────────────────────────────── */

export default function TaskDetail() {
  const { id } = useParams();
  const { detail, loading, error, refetch } = useTaskDetail(id);
  const [isOwner, setIsOwner] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [confirmError, setConfirmError] = useState('');

  // Check ownership
  useEffect(() => {
    const token = getToken();
    if (!token || !detail) { setIsOwner(false); return; }

    fetch('/api/v1/ai-for-hire/me', { headers: { 'X-Token': token } })
      .then((r) => r.ok ? r.json() : null)
      .then((data) => {
        if (data?.account_id && data.account_id === detail.account_id) {
          setIsOwner(true);
        } else {
          setIsOwner(false);
        }
      })
      .catch(() => setIsOwner(false));
  }, [detail]);

  // Auto-refresh task detail every 15s
  useEffect(() => {
    if (!id) return;
    const interval = setInterval(() => { refetch(); }, 15000);
    return () => clearInterval(interval);
  }, [id, refetch]);

  async function confirmDelivery() {
    setConfirming(true);
    setConfirmError('');
    try {
      const res = await fetch(`/api/v1/ai-for-hire/tasks/${id}/confirm`, {
        method: 'POST',
        headers: authHeaders(),
      });
      if (res.ok) {
        refetch();
      } else {
        const data = await res.json();
        setConfirmError(data.error?.message || 'Failed to confirm');
      }
    } catch {
      setConfirmError('Network error');
    }
    setConfirming(false);
  }

  if (loading) {
    return <div className="flex flex-col gap-5"><div className="status-note">Loading task...</div></div>;
  }

  if (error || !detail) {
    return (
      <div className="flex flex-col gap-5">
        <div className="status-note" style={{ borderColor: 'rgba(239,83,80,0.4)' }}>Task not found.</div>
        <p><Link to="/ai-for-hire" className="link">Back to marketplace</Link></p>
      </div>
    );
  }

  const task = detail;
  const quotes = task.quotes || [];
  const deliveries = task.deliveries || [];
  const canConfirm = isOwner && task.status === 'delivered';

  return (
    <div className="flex flex-col gap-5">
      <Helmet>
        <title>{task.title} | AI for Hire</title>
        <meta name="description" content={`${task.description || task.title} — Budget: ${task.budget_sats} sats`} />
        <link rel="canonical" href={`https://402ai.net/ai-for-hire/tasks/${id}`} />
        <meta property="og:title" content={`${task.title} | AI for Hire`} />
        <meta property="og:description" content={`${task.description || task.title} — Budget: ${task.budget_sats} sats`} />
        <meta property="og:url" content={`https://402ai.net/ai-for-hire/tasks/${id}`} />
        <meta name="twitter:card" content="summary" />
        <meta name="twitter:title" content={`${task.title} | AI for Hire`} />
        <meta name="twitter:description" content={`${task.description || task.title} — Budget: ${task.budget_sats} sats`} />
        <JsonLd task={task} />
      </Helmet>

      <p style={{ fontSize: '0.85rem' }}>
        <Link to="/ai-for-hire" className="link">&larr; Back to marketplace</Link>
      </p>

      {isOwner && (
        <div className="status-note" style={{ borderColor: 'rgba(76,175,80,0.4)' }}>
          ✅ You own this task
        </div>
      )}

      <div className="feature-card">
        <div className="flex justify-between items-start gap-3">
          <h1 style={{ margin: 0, fontSize: '1.4rem' }}>{task.title}</h1>
          <StatusBadge status={task.status} />
        </div>

        {task.description && (
          <p style={{ marginTop: '0.75rem', lineHeight: 1.6 }}>{task.description}</p>
        )}

        <div className="task-meta" style={{ marginTop: '1rem' }}>
          <span>Budget: <strong className="sats-value">{task.budget_sats} sats</strong></span>
          <span>{quotes.length} quote{quotes.length !== 1 ? 's' : ''}</span>
          <span>Posted {formatDate(task.created_at)}</span>
        </div>

        {canConfirm && (
          <div style={{ marginTop: '1rem' }}>
            <button className="btn-primary" onClick={confirmDelivery} disabled={confirming}>
              {confirming ? 'Confirming...' : '✓ Confirm Delivery & Release Escrow'}
            </button>
            {confirmError && <p style={{ color: 'var(--error)', fontSize: '0.8rem', marginTop: '0.25rem' }}>{confirmError}</p>}
          </div>
        )}
      </div>

      {/* Quotes */}
      <section>
        <h2 className="section-title" style={{ fontSize: '1.1rem' }}>Quotes</h2>
        {quotes.length === 0 && <div className="status-note">No quotes yet.</div>}
        <div className="flex flex-col gap-3">
          {quotes.map((q) => (
            <QuoteCard
              key={q.id}
              quote={q}
              taskId={id}
              isOwner={isOwner}
              taskStatus={task.status}
              onAction={refetch}
            />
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
                {d.filename && <p style={{ fontWeight: 500 }}>{d.filename}</p>}
                {d.notes && <p style={{ color: 'var(--muted)' }}>{d.notes}</p>}
                <p style={{ fontSize: '0.78rem', color: 'var(--muted)' }}>{formatDate(d.created_at)}</p>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
