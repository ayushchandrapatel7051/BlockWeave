'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Briefcase, X } from 'lucide-react';
import apiClient, { type CaseRecord } from '@/lib/api';

// Small modal that asks for the wallet owner's name and POSTs to the
// backend case-create endpoint. Used on the analysis (graph) page so
// investigators can save an in-progress analysis as a case.
export default function CreateCaseModal({
  open,
  analysisId,
  walletAddress,
  timeframe,
  onClose,
  onCreated,
}: {
  open: boolean;
  analysisId: string | null;
  walletAddress?: string | null;
  timeframe: string;
  onClose: () => void;
  onCreated?: (caseRecord: CaseRecord, alreadyExists: boolean) => void;
}) {
  const router = useRouter();
  const [ownerName, setOwnerName] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Reset the input every time the modal is (re)opened so the previous
  // submission's text doesn't leak across visits.
  useEffect(() => {
    if (open) {
      setOwnerName('');
      setError(null);
      setSubmitting(false);
    }
  }, [open]);

  // Escape closes the modal without saving — keeps keyboard navigation
  // consistent with the rest of the app's command-palette / panel modals.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open || !analysisId) return null;

  const submit = async () => {
    const name = ownerName.trim();
    if (!name) {
      setError('Owner name is required');
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const result = await apiClient.createCase({
        analysis_id: analysisId,
        owner_name: name,
        timeframe,
      });
      onCreated?.(result.case, result.already_exists);
    } catch (err) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setError(detail ?? 'Could not save the case. Is the backend running?');
    } finally {
      setSubmitting(false);
    }
  };

  const shortWallet = walletAddress
    ? walletAddress.length > 14
      ? `${walletAddress.slice(0, 8)}…${walletAddress.slice(-6)}`
      : walletAddress
    : '—';

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="create-case-title"
      onClick={onClose}
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 60,
        background: 'rgba(0,0,0,.65)',
        display: 'grid',
        placeItems: 'center',
        padding: '4vh 20px',
      }}
    >
      <div
        onClick={e => e.stopPropagation()}
        className="panel"
        style={{
          width: 'min(440px, 100%)',
          border: '1px solid var(--line-strong)',
          borderRadius: 8,
          boxShadow: '0 20px 60px rgba(0,0,0,.6)',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            padding: '14px 16px',
            borderBottom: '1px solid var(--line)',
          }}
        >
          <Briefcase size={16} color="var(--accent)" />
          <strong id="create-case-title" style={{ fontSize: 14, color: 'var(--ink-0)' }}>
            Create case
          </strong>
          <button
            className="icon-button"
            aria-label="Close"
            onClick={onClose}
            style={{ marginLeft: 'auto' }}
          >
            <X size={14} />
          </button>
        </div>

        <div style={{ padding: '18px 16px 14px' }}>
          <p
            style={{
              fontSize: 12,
              color: 'var(--ink-2)',
              margin: '0 0 14px',
              lineHeight: 1.5,
            }}
          >
            Save this wallet investigation as a case. The owner name, wallet
            address, timeframe, transaction graph and risk data will be stored.
          </p>

          <div
            className="mono"
            style={{
              fontSize: 10,
              color: 'var(--ink-3)',
              marginBottom: 14,
              padding: '8px 10px',
              background: 'var(--bg-2)',
              border: '1px solid var(--line)',
              borderRadius: 4,
              letterSpacing: '.02em',
              overflowWrap: 'anywhere',
            }}
          >
            <span style={{ color: 'var(--ink-3)' }}>WALLET · TIMEFRAME</span>
            <br />
            <span style={{ color: 'var(--ink-1)' }}>
              {shortWallet} · {timeframe}
            </span>
          </div>

          <label
            htmlFor="case-owner-name"
            style={{
              display: 'block',
              fontSize: 11,
              fontWeight: 600,
              color: 'var(--ink-3)',
              letterSpacing: '.06em',
              marginBottom: 6,
              textTransform: 'uppercase',
            }}
          >
            Owner name
          </label>
          <input
            id="case-owner-name"
            autoFocus
            value={ownerName}
            onChange={e => setOwnerName(e.target.value)}
            onKeyDown={e => {
              if (e.key === 'Enter' && !submitting) submit();
            }}
            placeholder="e.g. Jane Doe"
            disabled={submitting}
            style={{
              width: '100%',
              height: 38,
              padding: '0 12px',
              background: 'var(--bg-2)',
              border: '1px solid var(--line-strong)',
              borderRadius: 5,
              color: 'var(--ink-0)',
              fontSize: 13,
              outline: 'none',
            }}
            onFocus={e => (e.target.style.borderColor = 'var(--accent)')}
            onBlur={e => (e.target.style.borderColor = 'var(--line-strong)')}
          />

          {error && (
            <div
              style={{
                marginTop: 10,
                fontSize: 12,
                color: 'var(--crit)',
              }}
            >
              {error}
            </div>
          )}
        </div>

        <div
          style={{
            display: 'flex',
            justifyContent: 'flex-end',
            gap: 8,
            padding: '12px 16px',
            borderTop: '1px solid var(--line)',
          }}
        >
          <button
            type="button"
            className="btn-secondary"
            onClick={onClose}
            disabled={submitting}
            style={{ height: 34, padding: '0 14px' }}
          >
            Cancel
          </button>
          <button
            type="button"
            className="btn-primary"
            onClick={submit}
            disabled={submitting || !ownerName.trim()}
            style={{ height: 34, padding: '0 16px' }}
          >
            {submitting ? 'Saving…' : 'Create Case'}
          </button>
        </div>
      </div>
    </div>
  );
}
