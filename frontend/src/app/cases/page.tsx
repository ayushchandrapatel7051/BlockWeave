'use client';

import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import {
  AlertTriangle,
  Briefcase,
  Download,
  Eye,
  Filter,
  Plus,
  Search,
  Trash2,
  X,
} from 'lucide-react';
import apiClient, { type CaseRecord } from '@/lib/api';
import { DEFAULT_TIMEFRAME, isTimeframe, type Timeframe } from '@/lib/timeframe';
import CreateCaseFromScratchModal from '@/components/cases/CreateCaseFromScratchModal';

type StatusFilter = CaseRecord['status'] | 'all' | 'draft';

// Status filter options for the dropdown. The "draft" entry highlights
// in red because it's a higher-priority queue for analysts (un-claimed
// cases that still need an owner).
const STATUSES: Array<{ key: StatusFilter; label: string; red?: boolean }> = [
  { key: 'all', label: 'All Status' },
  { key: 'open', label: 'Active' },
  { key: 'investigation', label: 'In Progress' },
  { key: 'closed', label: 'Closed' },
  { key: 'draft', label: 'Draft (no owner)', red: true },
];

// Map a backend case record to the row shape the table needs. Pulled out of
// the render so the same logic runs for search-filtered rows, focused rows,
// and downloads.
function toRow(c: CaseRecord) {
  const risk = c.analysis?.risk_score ?? null;
  const chain = c.chain ?? c.analysis?.chain ?? '—';
  const vasp = c.analysis?.vasp_name ?? null;
  const shortWallet = c.wallet_address
    ? c.wallet_address.length > 16
      ? `${c.wallet_address.slice(0, 8)}…${c.wallet_address.slice(-6)}`
      : c.wallet_address
    : '—';
  return {
    record: c,
    caseNumber: c.case_number,
    title: c.title,
    owner: c.owner_name ?? '—',
    wallet: shortWallet,
    chain,
    risk,
    vasp,
    status: c.status,
    priority: c.priority,
    createdAt: c.created_at,
  };
}

function statusTone(status: CaseRecord['status']) {
  switch (status) {
    case 'closed':
      return { color: 'var(--ink-3)', bg: 'rgba(122, 135, 148, 0.18)' };
    case 'investigation':
      return { color: 'var(--warn)', bg: 'rgba(245, 165, 36, 0.18)' };
    case 'open':
    default:
      return { color: 'var(--info)', bg: 'rgba(107, 163, 255, 0.18)' };
  }
}

function priorityTone(priority: CaseRecord['priority']) {
  switch (priority) {
    case 'critical':
      return { color: 'var(--crit)', bg: 'rgba(255, 64, 80, 0.18)' };
    case 'high':
      return { color: 'var(--warn)', bg: 'rgba(245, 165, 36, 0.18)' };
    case 'medium':
      return { color: 'var(--info)', bg: 'rgba(107, 163, 255, 0.18)' };
    case 'low':
    default:
      return { color: 'var(--good)', bg: 'rgba(34, 211, 138, 0.18)' };
  }
}

function formatDate(iso: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toISOString().slice(0, 10);
}

function CasesInner() {
  const router = useRouter();
  const searchParams = useSearchParams();

  const [cases, setCases] = useState<CaseRecord[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
  const [focusedCaseId, setFocusedCaseId] = useState<string | null>(null);
  const rowRefs = useRef<Record<string, HTMLTableRowElement | null>>({});
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  // Bumped after a successful create so the table re-fetches even if the
  // search/filter values didn't change.
  const [refreshTick, setRefreshTick] = useState(0);

  // Re-fetch whenever the search query or status filter changes. Debounce
  // the text input so we don't hammer the backend on every keystroke.
  useEffect(() => {
    const handle = setTimeout(() => {
      let cancelled = false;
      setLoading(true);
      setError(null);
      apiClient
        .listCases({
          search: searchQuery.trim() || undefined,
          status:
            statusFilter === 'all' || statusFilter === 'draft' ? undefined : statusFilter,
          no_owner: statusFilter === 'draft' ? true : undefined,
        })
        .then(res => {
          if (cancelled) return;
          setCases(res.cases);
          setLoading(false);
        })
        .catch(err => {
          if (cancelled) return;
          const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
          setError(detail ?? 'Could not reach the case service.');
          setCases([]);
          setLoading(false);
        });
      return () => {
        cancelled = true;
      };
    }, 200);
    return () => clearTimeout(handle);
  }, [searchQuery, statusFilter, refreshTick]);

  // The analysis-page toast links here with ?focus=<case-id>; scroll the row
  // into view and flash it so the user sees the case they just created.
  useEffect(() => {
    const focus = searchParams?.get('focus');
    if (!focus) return;
    setFocusedCaseId(focus);
    const t = setTimeout(() => {
      const el = rowRefs.current[focus];
      if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      setTimeout(() => setFocusedCaseId(null), 2500);
    }, 200);
    return () => clearTimeout(t);
  }, [searchParams, cases]);

  const rows = useMemo(() => (cases ?? []).map(toRow), [cases]);

  const stats = useMemo(() => {
    const total = cases?.length ?? 0;
    return {
      total,
      active: cases?.filter(c => c.status === 'open').length ?? 0,
      critical: cases?.filter(c => c.priority === 'critical').length ?? 0,
      closed: cases?.filter(c => c.status === 'closed').length ?? 0,
    };
  }, [cases]);

  // Build the URL to reopen the case's transaction graph. We carry the
  // saved timeframe back through so the graph loads with the same window
  // the analyst was viewing when they saved the case.
  const analysisUrl = useCallback(
    (c: CaseRecord): string | null => {
      const analysisId = c.primary_analysis_id ?? c.analysis?.analysis_id;
      if (!analysisId) return null;
      const tf: Timeframe = isTimeframe(c.timeframe) ? c.timeframe : DEFAULT_TIMEFRAME;
      return `/analysis/${analysisId}?timeframe=${tf}`;
    },
    []
  );

  const viewCase = useCallback(
    (c: CaseRecord) => {
      const url = analysisUrl(c);
      if (url) router.push(url);
    },
    [analysisUrl, router]
  );

  const downloadCase = useCallback(async (c: CaseRecord) => {
    setDownloadError(null);
    setDownloadingId(c.id);
    try {
      const json = await apiClient.downloadCase(c.id);
      const blob = new Blob([json], { type: 'application/json' });
      const objectUrl = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = objectUrl;
      a.download = `case-${c.case_number}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(objectUrl);
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setDownloadError(detail ?? 'Could not download case data.');
    } finally {
      setDownloadingId(null);
    }
  }, []);

  const deleteCase = useCallback(async (c: CaseRecord) => {
    if (!window.confirm(`Delete case ${c.case_number}? This cannot be undone.`)) return;
    setDownloadError(null);
    setDeletingId(c.id);
    try {
      await apiClient.deleteCase(c.id);
      // Re-fetch so the table and the stat cards stay in sync.
      setRefreshTick(t => t + 1);
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setDownloadError(detail ?? 'Could not delete case.');
    } finally {
      setDeletingId(null);
    }
  }, []);

  return (
    <main
      className="workspace"
      style={{ gridColumn: '2', gridRow: '2', display: 'block', overflow: 'auto' }}
    >
      <div className="h-full flex flex-col bg-bg-0">
        <div className="p-6 border-b border-line">
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 18 }}>
            <Briefcase size={20} color="var(--accent)" />
            <h1 className="text-2xl font-bold text-ink-0">Case Management</h1>
          </div>
          <p style={{ color: 'var(--ink-3)', fontSize: 13, marginBottom: 22, maxWidth: 640 }}>
            Create a case directly from a wallet address, or from a wallet
            investigation on the analysis page. Search by case number, wallet,
            owner name or VASP. Newly saved cases appear here automatically
            and survive a page refresh.
          </p>

          <div className="grid grid-cols-4 gap-4 mb-6">
            <div className="panel p-4">
              <div className="text-xs text-ink-3 mb-1">TOTAL CASES</div>
              <div className="text-2xl font-semibold text-ink-0">{stats.total}</div>
            </div>
            <div className="panel p-4">
              <div className="text-xs text-ink-3 mb-1">ACTIVE</div>
              <div className="text-2xl font-semibold text-info">{stats.active}</div>
            </div>
            <div className="panel p-4">
              <div className="text-xs text-ink-3 mb-1">CRITICAL</div>
              <div className="text-2xl font-semibold text-crit">{stats.critical}</div>
            </div>
            <div className="panel p-4">
              <div className="text-xs text-ink-3 mb-1">CLOSED</div>
              <div className="text-2xl font-semibold text-ink-2">{stats.closed}</div>
            </div>
          </div>

          <div className="flex gap-3">
            <div className="flex-1 relative">
              <Search
                size={16}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-ink-3"
              />
              <input
                type="text"
                placeholder="Search cases, wallets, VASPs, owners..."
                value={searchQuery}
                onChange={e => setSearchQuery(e.target.value)}
                className="themed-input w-full"
                style={{ paddingLeft: 36 }}
              />
            </div>
            <button
              type="button"
              onClick={() => setCreateOpen(true)}
              title="Run a wallet analysis and save it as a new case"
              className="btn-primary"
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                height: 40,
                padding: '0 16px',
                whiteSpace: 'nowrap',
              }}
            >
              <Plus size={15} /> Create Case
            </button>
            <select
              value={statusFilter}
              onChange={e => setStatusFilter(e.target.value as typeof statusFilter)}
              className="themed-select"
            >
              {STATUSES.map(opt => (
                <option
                  key={opt.key}
                  value={opt.key}
                  style={opt.red ? { color: '#ef4c4c', fontWeight: 600 } : undefined}
                >
                  {opt.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="mini-button"
              onClick={() => {
                setSearchQuery('');
                setStatusFilter('all');
              }}
              disabled={!searchQuery && statusFilter === 'all'}
              title="Clear filters"
              style={{
                height: 40,
                padding: '0 16px',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                fontSize: 13,
                whiteSpace: 'nowrap',
              }}
            >
              <Filter size={14} /> Clear
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-auto custom-scrollbar p-6">
          <div className="panel">
            {error && (
              <div style={{ padding: 16, color: 'var(--crit)', fontSize: 13 }}>{error}</div>
            )}
            {downloadError && (
              <div
                style={{
                  padding: 12,
                  margin: 16,
                  background: 'rgba(255, 64, 80, .12)',
                  border: '1px solid rgba(255, 64, 80, .35)',
                  borderRadius: 5,
                  color: 'var(--crit)',
                  fontSize: 13,
                  display: 'flex',
                  alignItems: 'center',
                  gap: 8,
                }}
              >
                <AlertTriangle size={14} />
                {downloadError}
                <button
                  type="button"
                  className="icon-button"
                  style={{ marginLeft: 'auto' }}
                  onClick={() => setDownloadError(null)}
                  aria-label="Dismiss"
                >
                  <X size={12} />
                </button>
              </div>
            )}

            <table className="w-full">
              <thead className="border-b border-line">
                <tr>
                  <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">Risk</th>
                  <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">Case</th>
                  <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">Wallet</th>
                  <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">VASP</th>
                  <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">Chain</th>
                  <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">Status</th>
                  <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">Created</th>
                  <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody>
                {loading && (
                  <tr>
                    <td colSpan={8} className="p-8 text-center text-ink-3 text-sm">
                      Loading cases…
                    </td>
                  </tr>
                )}
                {!loading && rows.length === 0 && !error && (
                  <tr>
                    <td colSpan={8} className="p-8 text-center text-ink-3 text-sm">
                      <Briefcase size={28} style={{ opacity: 0.5, marginBottom: 8 }} />
                      <div>No cases yet.</div>
                      <div style={{ marginTop: 6, fontSize: 12, color: 'var(--ink-3)' }}>
                        Use the Create Case button above to analyze a
                        wallet and save it as a case.
                      </div>
                    </td>
                  </tr>
                )}
                {!loading &&
                  rows.map(row => {
                    const tone = statusTone(row.status);
                    const pTone = priorityTone(row.priority);
                    const isFocused = focusedCaseId === row.record.id;
                    const canOpen = Boolean(analysisUrl(row.record));
                    const isDownloading = downloadingId === row.record.id;
                    const isDeleting = deletingId === row.record.id;
                    return (
                      <tr
                        key={row.record.id}
                        ref={el => {
                          rowRefs.current[row.record.id] = el;
                        }}
                        className="border-b border-line hover:bg-bg-2 cursor-pointer transition-colors"
                        style={
                          isFocused
                            ? {
                                background: 'rgba(245, 165, 36, .12)',
                                boxShadow: 'inset 0 0 0 1px rgba(245, 165, 36, .45)',
                              }
                            : undefined
                        }
                        onClick={() => viewCase(row.record)}
                      >
                        <td className="p-4">
                          <div className="flex items-center gap-2">
                            <span
                              className={`text-sm font-semibold ${
                                row.risk == null
                                  ? 'text-ink-3'
                                  : row.risk >= 80
                                  ? 'text-crit'
                                  : row.risk < 40
                                  ? 'text-good'
                                  : 'text-warn'
                              }`}
                            >
                              {row.risk ?? '—'}
                            </span>
                            {row.risk != null && row.risk >= 80 && (
                              <AlertTriangle size={14} color="var(--crit)" />
                            )}
                          </div>
                          {row.priority && (
                            <div
                              style={{
                                marginTop: 4,
                                fontSize: 9,
                                fontWeight: 600,
                                padding: '1px 6px',
                                borderRadius: 3,
                                display: 'inline-block',
                                color: pTone.color,
                                background: pTone.bg,
                                textTransform: 'uppercase',
                                letterSpacing: '.06em',
                              }}
                            >
                              {row.priority}
                            </div>
                          )}
                        </td>
                        <td className="p-4">
                          <div className="mono text-sm font-semibold text-ink-0">
                            {row.caseNumber}
                          </div>
                          <div className="text-xs text-ink-3" style={{ marginTop: 2 }}>
                            {row.owner}
                            {row.record.timeframe ? ` · ${row.record.timeframe}` : ''}
                          </div>
                        </td>
                        <td className="p-4">
                          <div className="mono text-xs text-ink-1">{row.wallet}</div>
                        </td>
                        <td className="p-4 text-sm text-ink-1">{row.vasp ?? '—'}</td>
                        <td className="p-4">
                          <span className="chain">{row.chain}</span>
                        </td>
                        <td className="p-4">
                          <span
                            className="px-2 py-1 rounded text-xs font-medium"
                            style={{
                              color: tone.color,
                              background: tone.bg,
                              textTransform: 'capitalize',
                            }}
                          >
                            {row.status === 'investigation'
                              ? 'In Progress'
                              : row.status === 'open'
                              ? 'Active'
                              : row.status}
                          </span>
                        </td>
                        <td className="p-4">
                          <div className="text-xs text-ink-2">{formatDate(row.createdAt)}</div>
                        </td>
                        <td className="p-4">
                          <div className="flex gap-2">
                            <button
                              type="button"
                              className="icon-button"
                              onClick={e => {
                                e.stopPropagation();
                                viewCase(row.record);
                              }}
                              disabled={!canOpen}
                              title={
                                canOpen
                                  ? 'Open the transaction graph for this case'
                                  : 'No analysis linked to this case yet'
                              }
                              aria-label="View case"
                            >
                              <Eye size={14} />
                            </button>
                            <button
                              type="button"
                              className="icon-button"
                              onClick={e => {
                                e.stopPropagation();
                                downloadCase(row.record);
                              }}
                              disabled={isDownloading}
                              title={
                                isDownloading ? 'Downloading…' : 'Download case data (JSON)'
                              }
                              aria-label="Download case"
                            >
                              <Download size={14} />
                            </button>
                            <button
                              type="button"
                              className="icon-button danger"
                              onClick={e => {
                                e.stopPropagation();
                                deleteCase(row.record);
                              }}
                              disabled={isDeleting}
                              title={
                                isDeleting ? 'Deleting…' : 'Delete case'
                              }
                              aria-label="Delete case"
                            >
                              <Trash2 size={14} />
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <CreateCaseFromScratchModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={() => setRefreshTick(t => t + 1)}
      />
    </main>
  );
}

// useSearchParams requires a Suspense boundary in the App Router. We split
// the page into a thin wrapper so the static shell can stream while the
// inner component waits for search params.
export default function CasesPage() {
  return (
    <Suspense
      fallback={
        <main
          className="workspace"
          style={{ gridColumn: '2', gridRow: '2', display: 'grid', placeItems: 'center' }}
        >
          <span style={{ color: 'var(--ink-3)' }}>Loading cases…</span>
        </main>
      }
    >
      <CasesInner />
    </Suspense>
  );
}
