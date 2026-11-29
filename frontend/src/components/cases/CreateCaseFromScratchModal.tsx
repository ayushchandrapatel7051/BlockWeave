'use client';

import { useEffect, useRef, useState } from 'react';
import { Briefcase, Loader, X } from 'lucide-react';
import apiClient, { type CaseRecord } from '@/lib/api';
import { TIMEFRAMES, type Timeframe } from '@/lib/timeframe';

// Full create-from-scratch modal used on the Cases page. The user enters a
// wallet, timeframe and owner name; the modal kicks off the analysis,
// polls it to completion, then creates a case linked to that analysis.
// All three steps surface in a single dialog so the analyst sees the
// state of the whole pipeline.
type Phase = 'form' | 'analyzing' | 'polling' | 'creating' | 'done' | 'error';

export default function CreateCaseFromScratchModal({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated?: (caseRecord: CaseRecord) => void;
}) {
  const [wallet, setWallet] = useState('');
  const [timeframe, setTimeframe] = useState<Timeframe>('1mo');
  const [ownerName, setOwnerName] = useState('');
  const [phase, setPhase] = useState<Phase>('form');
  const [error, setError] = useState<string | null>(null);
  const [progressLabel, setProgressLabel] = useState<string>('');
  const ownerRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (open) {
      setWallet('');
      setOwnerName('');
      setTimeframe('1mo');
      setPhase('form');
      setError(null);
      setProgressLabel('');
      // Focus the wallet input so the analyst can paste and tab through.
      setTimeout(() => ownerRef.current?.focus(), 60);
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && phase === 'form') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose, phase]);

  if (!open) return null;

  const submit = async () => {
    const trimmedWallet = wallet.trim();
    const trimmedOwner = ownerName.trim();
    if (!trimmedWallet) {
      setError('Wallet address is required');
      return;
    }
    if (!trimmedOwner) {
      setError('Owner name is required');
      return;
    }
    setError(null);
    setPhase('analyzing');
    setProgressLabel('Submitting wallet for analysis…');

    try {
      const submitted = await apiClient.analyzeWallet({ wallet_address: trimmedWallet });
      const analysisId: string | undefined = submitted?.analysis_id;
      if (!analysisId) {
        throw new Error('Analysis service did not return an analysis ID');
      }

      // Poll the analysis until it completes or fails. The backend runs the
      // trace as a background task, so we wait a few seconds between polls.
      setPhase('polling');
      setProgressLabel('Tracing transactions on-chain…');
      const finalAnalysis = await pollAnalysis(analysisId, setProgressLabel);

      if (finalAnalysis.status === 'failed') {
        throw new Error(finalAnalysis.error ?? 'Analysis failed');
      }

      setPhase('creating');
      setProgressLabel('Saving case…');
      const created = await apiClient.createCase({
        analysis_id: analysisId,
        owner_name: trimmedOwner,
        timeframe,
      });

      setPhase('done');
      setProgressLabel('Saved.');
      onCreated?.(created.case);
      // Refresh the page list — a small delay so the toast/notice reads
      // "Saved" before the modal closes.
      setTimeout(() => onClose(), 600);
    } catch (err) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
        ?? (err as Error)?.message;
      setError(detail ?? 'Could not save the case. Is the backend running?');
      setPhase('error');
    }
  };

  const busy = phase !== 'form' && phase !== 'done' && phase !== 'error';

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="create-case-scratch-title"
      onClick={() => {
        if (!busy) onClose();
      }}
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
          width: 'min(480px, 100%)',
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
          <strong id="create-case-scratch-title" style={{ fontSize: 14, color: 'var(--ink-0)' }}>
            Create case from wallet
          </strong>
          <button
            className="icon-button"
            aria-label="Close"
            onClick={onClose}
            disabled={busy}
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
            Run a fresh on-chain analysis and save the result as a case. The
            wallet, transaction graph, risk and VASP data will be stored
            alongside the case record.
          </p>

          <label style={fieldLabelStyle} htmlFor="ccs-wallet">Wallet address</label>
          <input
            id="ccs-wallet"
            value={wallet}
            onChange={e => setWallet(e.target.value)}
            disabled={busy}
            placeholder="0x… or bc1…"
            style={inputStyle}
            onFocus={focusStyle}
            onBlur={blurStyle}
          />

          <label style={{ ...fieldLabelStyle, marginTop: 12 }}>Timeframe</label>
          <div
            role="group"
            aria-label="Timeframe"
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 2,
              padding: 2,
              border: '1px solid var(--line-strong)',
              borderRadius: 4,
              background: 'var(--bg-2)',
            }}
          >
            {TIMEFRAMES.map(tf => (
              <button
                key={tf.key}
                type="button"
                disabled={busy}
                onClick={() => setTimeframe(tf.key)}
                className={`mini-button ${timeframe === tf.key ? 'active' : ''}`}
                style={{ height: 24, padding: '0 9px', fontSize: 11 }}
              >
                {tf.label}
              </button>
            ))}
          </div>

          <label style={{ ...fieldLabelStyle, marginTop: 14 }} htmlFor="ccs-owner">Owner name</label>
          <input
            id="ccs-owner"
            ref={ownerRef}
            value={ownerName}
            onChange={e => setOwnerName(e.target.value)}
            onKeyDown={e => {
              if (e.key === 'Enter' && !busy) submit();
            }}
            disabled={busy}
            placeholder="e.g. Jane Doe"
            style={inputStyle}
            onFocus={focusStyle}
            onBlur={blurStyle}
          />

          {progressLabel && (
            <div
              style={{
                marginTop: 14,
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                padding: '8px 10px',
                background: 'var(--bg-2)',
                border: '1px solid var(--line)',
                borderRadius: 4,
                fontSize: 12,
                color: 'var(--ink-1)',
              }}
            >
              {busy && <Loader size={12} className="animate-spin" color="var(--accent)" />}
              <span>{progressLabel}</span>
            </div>
          )}

          {error && (
            <div style={{ marginTop: 12, fontSize: 12, color: 'var(--crit)' }}>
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
            disabled={busy}
            style={{ height: 34, padding: '0 14px' }}
          >
            Cancel
          </button>
          <button
            type="button"
            className="btn-primary"
            onClick={submit}
            disabled={busy || !wallet.trim() || !ownerName.trim()}
            style={{ height: 34, padding: '0 16px' }}
          >
            {phase === 'analyzing' || phase === 'polling'
              ? 'Tracing…'
              : phase === 'creating'
              ? 'Saving…'
              : 'Create Case'}
          </button>
        </div>
      </div>
    </div>
  );
}

const fieldLabelStyle: React.CSSProperties = {
  display: 'block',
  fontSize: 11,
  fontWeight: 600,
  color: 'var(--ink-3)',
  letterSpacing: '.06em',
  marginBottom: 6,
  textTransform: 'uppercase',
};

const inputStyle: React.CSSProperties = {
  width: '100%',
  height: 38,
  padding: '0 12px',
  background: 'var(--bg-2)',
  border: '1px solid var(--line-strong)',
  borderRadius: 5,
  color: 'var(--ink-0)',
  fontSize: 13,
  outline: 'none',
};

const focusStyle = (e: React.FocusEvent<HTMLInputElement>) =>
  (e.target.style.borderColor = 'var(--accent)');
const blurStyle = (e: React.FocusEvent<HTMLInputElement>) =>
  (e.target.style.borderColor = 'var(--line-strong)');

interface AnalysisPollResult {
  status: string;
  error?: string;
}

// Poll the analysis endpoint until it settles. Updates the progress label
// each iteration so the user sees the pipeline advancing through the
// attribution + risk phases.
async function pollAnalysis(
  analysisId: string,
  setLabel: (label: string) => void,
  opts: { maxAttempts?: number; intervalMs?: number } = {}
): Promise<AnalysisPollResult> {
  const maxAttempts = opts.maxAttempts ?? 60;
  const intervalMs = opts.intervalMs ?? 2000;
  for (let i = 0; i < maxAttempts; i++) {
    let status = 'processing';
    let error: string | undefined;
    try {
      const data = await apiClient.getAnalysisResult(analysisId);
      status = data?.status ?? 'processing';
      error = data?.error;
      if (status === 'processing') {
        // Tick the progress label so the user sees activity even on
        // multi-minute traces.
        const stages = [
          'Tracing transactions on-chain…',
          'Identifying VASPs…',
          'Calculating confidence…',
          'Assessing risk…',
        ];
        setLabel(stages[i % stages.length]);
      }
    } catch (err) {
      const status = (err as { response?: { status?: number } })?.response?.status;
      if (status === 404) {
        return { status: 'failed', error: 'Analysis not found.' };
      }
      // transient — keep polling
    }
    if (status === 'completed' || status === 'failed') {
      return { status, error };
    }
    await new Promise(resolve => setTimeout(resolve, intervalMs));
  }
  return { status: 'failed', error: 'Analysis timed out.' };
}
