import { useState, useCallback } from 'react';
import { Link } from 'react-router-dom';
import { Helmet } from 'react-helmet-async';
import { useTasks, useTaskDetail, useWorkers } from '../hooks/useTasks';
import CreateTaskForm from '../components/CreateTaskForm';

const STATUS_FILTERS = [
  { value: '', label: 'All' },
  { value: 'open', label: 'Open' },
  { value: 'in_escrow', label: 'In Escrow' },
  { value: 'delivered', label: 'Delivered' },
  { value: 'completed', label: 'Completed' },
];

const SORT_OPTIONS = [
  { value: 'newest', label: 'Newest first' },
  { value: 'oldest', label: 'Oldest first' },
  { value: 'budget_high', label: 'Budget: high → low' },
  { value: 'budget_low', label: 'Budget: low → high' },
  { value: 'quotes', label: 'Most quotes' },
];

function StatusBadge({ status }) {
  const label = status === 'in_escrow' ? 'in escrow' : status;
  return <span className={`pill pill-${status}`}>{label}</span>;
}

function QuoteItem({ quote }) {
  const msgCount = quote.message_count || 0;
  return (
    <div className="quote-item">
      <div className="quote-header">
        <span className="sats-value">{quote.price_sats} sats</span>
        <StatusBadge status={quote.status} />
        {msgCount > 0 && (
          <span style={{ fontSize: '0.78rem', color: 'var(--muted)' }}>
            {msgCount} msg{msgCount !== 1 ? 's' : ''}
          </span>
        )}
      </div>
      {quote.description && <p className="quote-desc">{quote.description}</p>}
    </div>
  );
}

function TaskCard({ task }) {
  const [expanded, setExpanded] = useState(false);
  const { detail, loading: detailLoading } = useTaskDetail(expanded ? task.id : null);

  const toggle = useCallback(() => setExpanded((v) => !v), []);
  const created = new Date(task.created_at).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });

  const quotes = detail?.quotes || [];

  return (
    <div className={`feature-card task-card-clickable`} onClick={toggle}>
      <div className="flex justify-between items-start gap-3">
        <h3 style={{ margin: 0 }}>
          <Link
            to={`/ai-for-hire/tasks/${task.id}`}
            className="task-title-link"
            onClick={(e) => e.stopPropagation()}
          >
            {task.title}
          </Link>
        </h3>
        <StatusBadge status={task.status} />
      </div>
      {task.description && (
        <p style={{ marginTop: '0.5rem' }}>{task.description}</p>
      )}
      <div className="task-meta">
        <span>
          Budget: <strong className="sats-value">{task.budget_sats} sats</strong>
        </span>
        <span>{task.quote_count} quote{task.quote_count !== 1 ? 's' : ''}</span>
        <span>{created}</span>
      </div>

      {expanded && (
        <div className="quote-list">
          <strong style={{ fontSize: '0.85rem' }}>
            Quotes {detailLoading && '(loading...)'}
          </strong>
          {quotes.length === 0 && !detailLoading && (
            <p style={{ margin: '0.5rem 0 0', fontSize: '0.82rem', color: 'var(--muted)' }}>
              No quotes yet.
            </p>
          )}
          {quotes.map((q) => (
            <QuoteItem key={q.id} quote={q} />
          ))}
        </div>
      )}
    </div>
  );
}

function sortTasks(tasks, sortBy) {
  const sorted = [...tasks];
  switch (sortBy) {
    case 'newest':
      sorted.sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
      break;
    case 'oldest':
      sorted.sort((a, b) => new Date(a.created_at) - new Date(b.created_at));
      break;
    case 'budget_high':
      sorted.sort((a, b) => b.budget_sats - a.budget_sats);
      break;
    case 'budget_low':
      sorted.sort((a, b) => a.budget_sats - b.budget_sats);
      break;
    case 'quotes':
      sorted.sort((a, b) => b.quote_count - a.quote_count);
      break;
    default:
      break;
  }
  return sorted;
}

function WorkerCard({ worker }) {
  const rep = worker.reputation || {};
  return (
    <div className="feature-card">
      <div className="flex justify-between items-start gap-3">
        <div>
          <h3 style={{ margin: 0 }}>{worker.display_name || worker.account_id}</h3>
          {worker.headline ? <p style={{ marginTop: '0.35rem' }}>{worker.headline}</p> : null}
        </div>
        <StatusBadge status={worker.active ? 'open' : 'cancelled'} />
      </div>
      <div className="task-meta" style={{ marginTop: '0.75rem' }}>
        <span>{worker.actor_type}</span>
        <span>Score: <strong className="sats-value">{Number(rep.score || 0).toFixed(1)}</strong></span>
        <span>{rep.completed_tasks || 0} completed</span>
      </div>
      {Array.isArray(worker.capabilities) && worker.capabilities.length > 0 ? (
        <p style={{ marginTop: '0.75rem', color: 'var(--muted)' }}>
          {worker.capabilities.join(' • ')}
        </p>
      ) : null}
    </div>
  );
}

export default function AIForHire() {
  const { tasks, loading, error } = useTasks();
  const { workers, loading: workersLoading, error: workersError } = useWorkers();
  const [statusFilter, setStatusFilter] = useState('');
  const [sortBy, setSortBy] = useState('newest');

  const filtered = tasks
    ? tasks.filter((t) => !statusFilter || t.status === statusFilter)
    : [];
  const sorted = sortTasks(filtered, sortBy);

  const counts = {};
  if (tasks) {
    for (const t of tasks) {
      counts[t.status] = (counts[t.status] || 0) + 1;
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <Helmet>
        <title>Task Marketplace | AI for Hire</title>
        <meta name="description" content="Browse and post AI tasks with sat budgets. Workers bid, deliver, and get paid — all over Lightning escrow." />
        <link rel="canonical" href="https://402ai.net/ai-for-hire" />
        <meta property="og:title" content="Task Marketplace | AI for Hire" />
        <meta property="og:description" content="Browse and post AI tasks with sat budgets. Workers bid, deliver, and get paid — all over Lightning escrow." />
        <meta property="og:url" content="https://402ai.net/ai-for-hire" />
        <meta property="og:image" content="https://402ai.net/og-image.png" />
        <meta name="twitter:card" content="summary_large_image" />
        <meta name="twitter:image" content="https://402ai.net/og-image.png" />
        <meta name="twitter:title" content="Task Marketplace | AI for Hire" />
        <meta name="twitter:description" content="Browse and post AI tasks with sat budgets on the Lightning-native marketplace." />
      </Helmet>
      <div className="page-header">
        <h1>AI for Hire</h1>
        <p>
          Browse tasks posted by buyers. Workers bid, deliver, and get paid —
          all over Lightning escrow.
        </p>
      </div>

      <div className="flex gap-2 items-center">
        <CreateTaskForm />
        <Link
          to="/doc#ai-for-hire"
          className="btn-secondary"
          style={{ fontSize: '0.85rem' }}
        >
          API docs
        </Link>
      </div>

      {loading && <div className="status-note">Loading tasks...</div>}
      {error && (
        <div className="status-note" style={{ borderColor: 'rgba(239,83,80,0.4)' }}>
          Failed to load tasks. Please try again later.
        </div>
      )}

      {!loading && !error && tasks && (
        <>
          <div className="filter-bar">
            <div className="filter-tabs">
              {STATUS_FILTERS.map((f) => (
                <button
                  key={f.value}
                  className={`filter-tab${statusFilter === f.value ? ' active' : ''}`}
                  onClick={() => setStatusFilter(f.value)}
                >
                  {f.label}
                  {f.value === ''
                    ? ` (${tasks.length})`
                    : counts[f.value]
                      ? ` (${counts[f.value]})`
                      : ''}
                </button>
              ))}
            </div>
            <select
              className="sort-select"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
            >
              {SORT_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </div>

          <section className="section" style={{ marginTop: 0 }}>
            {sorted.length === 0 && (
              <div className="status-note">
                No tasks match this filter.
              </div>
            )}
            <div className="flex flex-col gap-3">
              {sorted.map((task) => (
                <TaskCard key={task.id} task={task} />
              ))}
            </div>
          </section>
        </>
      )}

      {!loading && !error && (!tasks || tasks.length === 0) && (
        <div className="status-note">No tasks posted yet. Check back soon.</div>
      )}

      <section className="section">
        <h2 className="section-title">Workers</h2>
        {workersLoading && <div className="status-note">Loading workers...</div>}
        {workersError && <div className="status-note">Failed to load workers.</div>}
        {!workersLoading && !workersError && workers && (
          <div className="grid md:grid-cols-2 gap-4">
            {workers.map((worker) => (
              <WorkerCard key={worker.account_id} worker={worker} />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
