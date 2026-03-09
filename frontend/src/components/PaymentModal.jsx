import { useState, useEffect, useRef, useCallback } from 'react';
import { QRCodeSVG } from 'qrcode.react';

const TOKEN_KEY = 'abl_token';

function copyToClipboard(text, setCopied) {
  navigator.clipboard.writeText(text).then(() => {
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  });
}

/**
 * PaymentModal — shows a Lightning invoice QR, polls for payment, calls onPaid.
 *
 * Props:
 *   invoice     — Lightning BOLT11 invoice string
 *   paymentHash — hex payment hash for polling
 *   amountSats  — amount in sats (display only)
 *   token       — optional new token from 402 response (saved on payment)
 *   onPaid      — callback({ token, balance_sats })
 *   onCancel    — callback to close modal
 */
export default function PaymentModal({ invoice, paymentHash, amountSats, token, onPaid, onCancel }) {
  const [status, setStatus] = useState('pending');
  const [copied, setCopied] = useState(false);
  const pollRef = useRef(null);

  const poll = useCallback(async () => {
    try {
      const headers = {};
      const savedToken = token || localStorage.getItem(TOKEN_KEY);
      if (savedToken) headers['X-Token'] = savedToken;

      const res = await fetch(`/api/v1/topup/status/${paymentHash}`, { headers });
      const data = await res.json();

      if (data.status === 'paid') {
        clearInterval(pollRef.current);
        setStatus('paid');
        // Save token
        const finalToken = data.token || token;
        if (finalToken) {
          localStorage.setItem(TOKEN_KEY, finalToken);
        }
        onPaid({ token: finalToken, balance_sats: data.balance_sats });
      }
    } catch {
      // keep polling
    }
  }, [paymentHash, token, onPaid]);

  useEffect(() => {
    pollRef.current = setInterval(poll, 2500);
    return () => clearInterval(pollRef.current);
  }, [poll]);

  return (
    <div className="modal-overlay" onClick={onCancel}>
      <div className="feature-card modal-card" onClick={(e) => e.stopPropagation()}>
        <h3 style={{ margin: '0 0 0.5rem' }}>⚡ Pay {amountSats} sats</h3>
        <p style={{ fontSize: '0.85rem', color: 'var(--muted)', margin: '0 0 1rem' }}>
          Scan with any Lightning wallet
        </p>

        <div style={{ background: '#fff', padding: '1rem', borderRadius: '8px', display: 'inline-block' }}>
          <QRCodeSVG value={invoice} size={220} />
        </div>

        <div style={{ marginTop: '1rem' }}>
          <button
            className="btn-secondary"
            onClick={() => copyToClipboard(invoice, setCopied)}
            style={{ fontSize: '0.8rem' }}
          >
            {copied ? '✓ Copied' : 'Copy invoice'}
          </button>
        </div>

        <p style={{ fontSize: '0.78rem', color: 'var(--muted)', marginTop: '1rem' }}>
          {status === 'paid' ? '✅ Payment received!' : 'Waiting for payment...'}
        </p>

        <button
          onClick={onCancel}
          style={{
            marginTop: '0.5rem',
            background: 'none',
            border: 'none',
            color: 'var(--muted)',
            cursor: 'pointer',
            fontSize: '0.8rem',
          }}
        >
          Cancel
        </button>
      </div>
    </div>
  );
}
