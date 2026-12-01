'use client';

import { useEffect, useMemo, useState } from 'react';
import { ArrowRight, Check, ExternalLink, Pin, Search } from 'lucide-react';
import apiClient from '@/lib/api';
import { pinCaseTransaction } from '@/lib/case-workspace';

export interface TraceTransfer {
  id: string;
  source: string;
  target: string;
  tx_hash: string;
  value: number;
  timestampMs: number;
  asset?: string;
  outsideWindow: boolean;
}

const pageSize = 15;
const dateFormat = new Intl.DateTimeFormat('en-GB', {
  dateStyle: 'medium',
  timeStyle: 'short',
  timeZone: 'UTC',
});

const truncate = (value: string) => value.length > 16 ? `${value.slice(0, 8)}…${value.slice(-6)}` : value;

type PinState = { caseId: string; hashes: Set<string> } | null;

function mergePins(previous: PinState, caseId: string, hashes: string[]): PinState {
  const next = new Set(previous?.caseId === caseId ? previous.hashes : []);
  hashes.forEach(hash => next.add(hash.toLowerCase()));
  return { caseId, hashes: next };
}

export default function AnalysisTransferList({
  transfers, selectedId, chain, caseId, onCreateCase,
}: {
  transfers: TraceTransfer[];
  selectedId: string | null;
  chain: string;
  caseId?: string;
  onCreateCase: () => void;
}) {
  const [query, setQuery] = useState('');
  const [limit, setLimit] = useState(pageSize);
  const [pinning, setPinning] = useState<string | null>(null);
  const [pinState, setPinState] = useState<PinState>(null);
  const pins = pinState?.caseId === caseId ? pinState?.hashes : undefined;
  const [pinLoadError, setPinLoadError] = useState(false);
  const [feedback, setFeedback] = useState<{ hash: string; message: string; error?: boolean } | null>(null);
  const endpoint = chain === 'bitcoin' ? 'https://blockstream.info/tx/' : 'https://etherscan.io/tx/';
  const matching = useMemo(() => {
    const term = query.trim().toLowerCase();
    return transfers.filter(transfer => (
      (!selectedId || transfer.source === selectedId || transfer.target === selectedId)
      && (!term || [transfer.tx_hash, transfer.source, transfer.target].some(value => value.toLowerCase().includes(term)))
    )).sort((a, b) => (b.timestampMs || 0) - (a.timestampMs || 0));
  }, [transfers, selectedId, query]);

  useEffect(() => {
    if (!caseId) return;
    const controller = new AbortController();
    setPinLoadError(false);
    apiClient.getCaseWorkspace(caseId, controller.signal).then(workspace => {
      if (controller.signal.aborted) return;
      const hashes = workspace.activity.flatMap(activity => activity.kind === 'evidence' ? [activity.detail.tx_hash] : []);
      setPinState(previous => mergePins(previous, caseId, hashes));
    }).catch(() => {
      if (!controller.signal.aborted) setPinLoadError(true);
    });
    return () => controller.abort();
  }, [caseId]);

  async function pinTransfer(hash: string) {
    if (!caseId || pinning || pins?.has(hash.toLowerCase())) return;
    setPinning(hash);
    setFeedback(null);
    try {
      await pinCaseTransaction(caseId, hash);
      setPinState(previous => mergePins(previous, caseId, [hash]));
      setFeedback({ hash, message: 'Transaction pinned to the case.' });
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: unknown } } }).response?.data?.detail;
      setFeedback({ hash, message: typeof detail === 'string' ? detail : 'Could not pin this transaction. Try again.', error: true });
    } finally {
      setPinning(null);
    }
  }

  return (
    <section aria-labelledby="analysis-transfers-title">
      <h2 id="analysis-transfers-title" className="explorer-subtitle">
        {selectedId ? 'Entity transfers' : 'Traced transfers'} <span>{matching.length}</span>
      </h2>
      {transfers.length > 0 && (
        <div className="workspace-search mb-3">
          <Search size={14} aria-hidden="true" />
          <input type="search" className="themed-input" aria-label="Find a transfer" placeholder="Hash or address…" value={query} onChange={event => { setQuery(event.target.value); setLimit(pageSize); }} />
        </div>
      )}
      {!caseId && matching.length > 0 && (
        <div className="mb-3 grid gap-2 rounded border border-line px-3 py-2 text-xs text-ink-1">
          <p>Create a case to pin transactions as evidence.</p>
          <button className="btn-secondary justify-self-start" type="button" onClick={onCreateCase}>Create case</button>
        </div>
      )}
      {pinLoadError && <p className="mb-3 text-xs text-warn" role="status">Saved pins are temporarily unavailable.</p>}
      {matching.length > 0 ? (
        <ul className="grid gap-2">
          {matching.slice(0, limit).map((transfer, index) => {
            const pinned = pins?.has(transfer.tx_hash.toLowerCase());
            return (
              <li key={`${transfer.id}:${index}`} className="grid gap-2 rounded-md border border-line bg-bg-2 p-3 text-xs">
                <div className="flex flex-wrap justify-between gap-2">
                  <a title={transfer.tx_hash} href={endpoint + encodeURIComponent(transfer.tx_hash)} target="_blank" rel="noreferrer" className="mono flex items-center gap-1 text-info" aria-label={`View transaction ${transfer.tx_hash} in block explorer`}>
                    {truncate(transfer.tx_hash)} <ExternalLink size={11} aria-hidden="true" />
                  </a>
                  <strong className="text-ink-0">{transfer.value} {transfer.asset || (chain === 'bitcoin' ? 'BTC' : 'ETH')}</strong>
                </div>
                <div className="mono flex flex-wrap items-center gap-1 text-ink-1">
                  <span title={transfer.source}>{truncate(transfer.source)}</span>
                  <ArrowRight size={11} aria-label="to" />
                  <span title={transfer.target}>{truncate(transfer.target)}</span>
                </div>
                <div className="text-ink-2">
                  {Number.isFinite(transfer.timestampMs) ? `${dateFormat.format(transfer.timestampMs)} UTC` : 'Time unavailable'}
                  {transfer.outsideWindow && <span className="ml-2 text-warn">Outside date range</span>}
                </div>
                {caseId && (
                  <button className="mini-button justify-self-start" type="button" disabled={Boolean(pinning) || pinned} onClick={() => pinTransfer(transfer.tx_hash)} aria-label={pinned ? `Pinned ${transfer.tx_hash}` : `Pin transaction ${transfer.tx_hash}`}>
                    {pinned ? <Check size={12} /> : <Pin size={12} />}
                    {pinned ? 'Pinned' : pinning === transfer.tx_hash ? 'Pinning…' : 'Pin to case'}
                  </button>
                )}
                {feedback?.hash === transfer.tx_hash && <p className={feedback.error ? 'text-crit' : 'text-good'} role={feedback.error ? 'alert' : 'status'}>{feedback.message}</p>}
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="rounded border border-line p-3 text-xs text-ink-1">{query.trim() ? 'No transfers match this search.' : 'No transfers with a transaction hash in this view.'}</p>
      )}
      {matching.length > limit && <button className="btn-secondary mt-3" type="button" onClick={() => setLimit(value => value + pageSize)}>Show more transfers</button>}
    </section>
  );
}
