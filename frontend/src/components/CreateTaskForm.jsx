import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import PaymentModal from './PaymentModal';

const TOKEN_KEY = 'abl_token';

export default function CreateTaskForm() {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [budgetSats, setBudgetSats] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [payment, setPayment] = useState(null); // { invoice, paymentHash, amountSats, token }
  const [newToken, setNewToken] = useState(null);

  async function submitTask() {
    setError('');
    setSubmitting(true);

    const token = localStorage.getItem(TOKEN_KEY);
    const headers = { 'Content-Type': 'application/json' };
    if (token) headers['X-Token'] = token;

    const body = {
      title: title.trim(),
      description: description.trim(),
      budget_sats: parseInt(budgetSats, 10),
    };

    try {
      const res = await fetch('/api/v1/ai-for-hire/tasks', {
        method: 'POST',
        headers,
        body: JSON.stringify(body),
      });

      if (res.status === 201) {
        const data = await res.json();
        setOpen(false);
        navigate(`/ai-for-hire/tasks/${data.id}`);
        return;
      }

      if (res.status === 402) {
        const data = await res.json();
        // Save new token if provided (auto-created account)
        if (data.token) {
          localStorage.setItem(TOKEN_KEY, data.token);
          setNewToken(data.token);
        }
        setPayment({
          invoice: data.invoice,
          paymentHash: data.payment_hash,
          amountSats: data.amount_sats,
          token: data.token || token,
        });
        setSubmitting(false);
        return;
      }

      const data = await res.json();
      setError(data.error?.message || 'Failed to create task');
    } catch {
      setError('Network error');
    }
    setSubmitting(false);
  }

  function handlePaid() {
    setPayment(null);
    // Retry the submission now that we have balance
    submitTask();
  }

  function validate() {
    if (!title.trim()) return 'Title is required';
    const budget = parseInt(budgetSats, 10);
    if (!budget || budget <= 0) return 'Budget must be a positive number';
    return null;
  }

  function handleSubmit(e) {
    e.preventDefault();
    const err = validate();
    if (err) { setError(err); return; }
    submitTask();
  }

  if (!open) {
    return (
      <button className="btn-primary" onClick={() => setOpen(true)}>
        + Post a Task
      </button>
    );
  }

  return (
    <>
      <div className="feature-card">
        <h3 style={{ margin: '0 0 1rem' }}>Post a Task</h3>
        <form onSubmit={handleSubmit} className="flex flex-col gap-3">
          <div>
            <label style={{ fontSize: '0.85rem', fontWeight: 500 }}>Title *</label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Generate 10 product descriptions"
              className="form-input"
              maxLength={200}
            />
          </div>
          <div>
            <label style={{ fontSize: '0.85rem', fontWeight: 500 }}>Description</label>
            <textarea
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Describe what you need done..."
              className="form-input"
              rows={3}
            />
          </div>
          <div>
            <label style={{ fontSize: '0.85rem', fontWeight: 500 }}>Budget (sats) *</label>
            <input
              type="number"
              value={budgetSats}
              onChange={(e) => setBudgetSats(e.target.value)}
              placeholder="e.g. 500"
              className="form-input"
              min={1}
            />
          </div>
          {error && (
            <p style={{ color: 'var(--error)', fontSize: '0.85rem', margin: 0 }}>{error}</p>
          )}
          <div className="flex gap-2">
            <button type="submit" className="btn-primary" disabled={submitting}>
              {submitting ? 'Posting...' : 'Post Task — 10 sats ⚡'}
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setOpen(false)}
            >
              Cancel
            </button>
          </div>
          <p style={{ fontSize: '0.78rem', color: 'var(--muted)', margin: 0 }}>
            Posting costs 10 sats. No account needed — pay with Lightning.
          </p>
        </form>
      </div>

      {newToken && (
        <div className="status-note" style={{ borderColor: 'rgba(76,175,80,0.4)', marginTop: '0.5rem' }}>
          <strong>🔑 Your account token:</strong>{' '}
          <code style={{ fontSize: '0.8rem', wordBreak: 'break-all' }}>{newToken}</code>
          <p style={{ fontSize: '0.78rem', margin: '0.5rem 0 0', color: 'var(--muted)' }}>
            Save this token — you'll need it to manage your tasks. It's also saved in your browser.
          </p>
          <button
            className="btn-secondary"
            style={{ marginTop: '0.5rem', fontSize: '0.78rem' }}
            onClick={() => setNewToken(null)}
          >
            Dismiss
          </button>
        </div>
      )}

      {payment && (
        <PaymentModal
          invoice={payment.invoice}
          paymentHash={payment.paymentHash}
          amountSats={payment.amountSats}
          token={payment.token}
          onPaid={handlePaid}
          onCancel={() => setPayment(null)}
        />
      )}
    </>
  );
}
