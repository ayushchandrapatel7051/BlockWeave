'use client';

import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import {
  AlertTriangle,
  ArrowRight,
  ClipboardList,
  FileSearch,
  RefreshCw,
  ScanLine,
  Briefcase,
  Download,
  Eye,
  Plus,
  Search,
  Trash2,
  X,
} from 'lucide-react';
import apiClient, { type CaseRecord } from '@/lib/api';
import { DataSource } from '@/components/layout/DataSource';
import { WorkspaceHeader, WorkspaceMetrics } from '@/components/layout/WorkspaceHeader';
import CreateCaseFromScratchModal from '@/components/cases/CreateCaseFromScratchModal';

type StatusFilter = CaseRecord['status'] | 'all' | 'draft';

const STATUSES: Array<{ key: StatusFilter; label: string }> = [
  { key: 'all', label: 'All Status' },
  { key: 'open', label: 'Active' },
  { key: 'investigation', label: 'In Progress' },
  { key: 'closed', label: 'Closed' },
  { key: 'draft', label: 'Unassigned' },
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
  const [checkedAt, setCheckedAt] = useState<string>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
  const [previewCaseId, setPreviewCaseId] = useState<string | null>(null);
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
    let cancelled = false;
    const handle = setTimeout(() => {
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
          setCheckedAt(new Date().toISOString());
          setLoading(false);
        })
        .catch(err => {
          if (cancelled) return;
          const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
          setError(detail ?? 'Could not reach the case service.');
          setCases([]);
          setLoading(false);
        });
    }, 200);
    return () => {
      cancelled = true;
      clearTimeout(handle);
    };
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
      inProgress: cases?.filter(c => c.status === 'investigation').length ?? 0,
    };
  }, [cases]);

  const viewCase = useCallback(
    (c: CaseRecord) => {
      router.push(`/cases/${c.id}`);
    },
    [router]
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

  const hasFilters = searchQuery.trim() !== '' || statusFilter !== 'all';
  const preview = rows.find(row => row.record.id === (previewCaseId ?? focusedCaseId)) ?? rows[0];
  const clearFilters = () => {
    setSearchQuery('');
    setStatusFilter('all');
  };

  return (
    <main className="workspace-page custom-scrollbar">
      <div className="workspace-content investigator-page">
        <WorkspaceHeader
          icon={Briefcase}
          title="Case Management"
          description="Review wallet investigations, collect evidence, and prepare case reports."
          actions={
            <>
              <button className="btn-secondary" onClick={() => setRefreshTick(tick => tick + 1)} disabled={loading} aria-label="Refresh cases">
                <RefreshCw size={14} /> Refresh
              </button>
              <button type="button" className="btn-primary" onClick={() => setCreateOpen(true)} disabled={Boolean(error)}>
                <Plus size={15} /> Create Case
              </button>
            </>
          }
        />
        {!error && checkedAt && <DataSource source="Workspace cases" updatedAt={checkedAt} />}
        <WorkspaceMetrics metrics={[
          { label: hasFilters ? 'Matching cases' : 'All cases', value: cases && !error ? stats.total : '—' },
          { label: 'Active', value: cases && !error ? stats.active : '—', tone: 'info' },
          { label: 'In progress', value: cases && !error ? stats.inProgress : '—', tone: 'warn' },
          { label: 'Critical priority', value: cases && !error ? stats.critical : '—', tone: 'crit' },
        ]} />
        <div className="case-workspace-grid">
          <section className="panel case-workspace-table" aria-label="Investigations">
            <div className="explorer-bar">
              <div className="flex items-center gap-2">
                <h2 className="font-semibold">Investigation queue</h2>
                {cases && !error && <span className="chain mono">{rows.length} CASES</span>}
              </div>
              <span className={error ? 'text-crit text-xs' : 'text-ink-2 text-xs'}>
                {loading ? 'Refreshing…' : error ? 'Service unavailable' : 'Case service connected'}
              </span>
            </div>
            {!error && (
              <div className="case-queue-tools">
                <div className="case-filter-tabs" role="group" aria-label="Filter by case status">
                  {STATUSES.map(option => (
                    <button key={option.key} className="mini-button" aria-pressed={statusFilter === option.key} onClick={() => setStatusFilter(option.key)}>
                      {option.key === 'all' ? 'All cases' : option.key === 'draft' ? 'Unassigned' : option.label}
                    </button>
                  ))}
                </div>
                <div className="workspace-search">
                  <Search size={15} aria-hidden="true" />
                  <input type="search" className="themed-input" aria-label="Search cases" placeholder="Case number, wallet, VASP, or owner…" value={searchQuery} onChange={event => setSearchQuery(event.target.value)} />
                </div>
              </div>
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

          {error ? (
            <div className="workspace-service-state" role="alert">
              <span className="workspace-service-icon"><AlertTriangle size={22} aria-hidden="true" /></span>
              <h3>Case service unavailable</h3>
              <p>{error}</p>
              <button className="btn-secondary" onClick={() => setRefreshTick(tick => tick + 1)}><RefreshCw size={14} /> Retry connection</button>
            </div>
          ) : loading && !cases ? (
            <div className="workspace-service-state" role="status"><h3>Loading investigations…</h3></div>
          ) : !rows.length ? (
            <div className="workspace-service-state">
              <span className="workspace-service-icon"><ClipboardList size={22} aria-hidden="true" /></span>
              <h3>{hasFilters ? 'No cases match your filters' : 'Start your first investigation'}</h3>
              <p>{hasFilters ? 'Clear the search and status filters to see your full queue.' : 'Enter a wallet address to trace activity. Save the investigation with an owner and a timeframe so it is easy to find again.'}</p>
              {hasFilters ? (
                <button className="btn-secondary" onClick={clearFilters}>Clear filters</button>
              ) : (
                <button className="btn-primary" onClick={() => setCreateOpen(true)}><Plus size={15} /> Create Case</button>
              )}
            </div>
          ) : (
          <div className="workspace-table-scroll">
            <table className="workspace-table">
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
                {rows.map(row => {
                    const tone = statusTone(row.status);
                    const pTone = priorityTone(row.priority);
                    const isFocused = preview?.record.id === row.record.id;
                    const isDownloading = downloadingId === row.record.id;
                    const isDeleting = deletingId === row.record.id;
                    return (
                      <tr
                        key={row.record.id}
                        ref={el => {
                          rowRefs.current[row.record.id] = el;
                        }}
                        className="cursor-pointer border-b border-line hover:bg-bg-2"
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
                          <button
                            className="mono text-left text-sm font-semibold hover:text-accent"
                            aria-label={`Preview case ${row.caseNumber}`}
                            aria-pressed={isFocused}
                            onClick={event => {
                              event.stopPropagation();
                              setPreviewCaseId(row.record.id);
                            }}
                          >
                            {row.caseNumber}
                          </button>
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
                              title="Open case workspace"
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
          )}
          </section>

          <aside className="panel case-review-panel" aria-label={preview && !error ? 'Case preview' : 'Investigation workflow'}>
            <div className="explorer-bar"><h2 className="font-semibold">{preview && !error ? 'Case preview' : 'Investigation workflow'}</h2></div>
            {preview && !error ? (
              <div className="p-4">
                <span className="mono text-xs text-accent">{preview.caseNumber}</span>
                <h3 className="mt-1 text-balance break-words text-base font-semibold">{preview.title}</h3>
                <dl className="explorer-facts">
                  <div><dt>Owner</dt><dd>{preview.owner}</dd></div>
                  <div><dt>Priority</dt><dd className="capitalize" style={{ color: priorityTone(preview.priority).color }}>{preview.priority}</dd></div>
                  <div><dt>Risk score</dt><dd className="mono">{preview.risk != null ? preview.risk + '/100' : '—'}</dd></div>
                  <div><dt>Provider</dt><dd>{preview.vasp ?? '—'}</dd></div>
                  <div><dt>Timeframe</dt><dd className="mono">{preview.record.timeframe ?? '—'}</dd></div>
                  <div><dt>Created (UTC)</dt><dd className="mono">{formatDate(preview.createdAt)}</dd></div>
                </dl>
                <button className="btn-secondary mt-4" onClick={() => viewCase(preview.record)}>
                  Open case workspace <ArrowRight size={14} />
                </button>
              </div>
            ) : (
              <ol className="case-workflow">
                <li><ScanLine size={16} /><div><strong>Trace a wallet</strong><p>Start from an address and a chain.</p></div></li>
                <li><FileSearch size={16} /><div><strong>Review the analysis</strong><p>Inspect counterparties, risk, and attribution.</p></div></li>
                <li><ClipboardList size={16} /><div><strong>Build the case</strong><p>Pin relevant transfers, record findings, and draft a report.</p></div></li>
              </ol>
            )}
          </aside>
        </div>
      </div>

      <CreateCaseFromScratchModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={viewCase}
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
        <main className="workspace-page grid place-items-center">
          <span style={{ color: 'var(--ink-3)' }}>Loading cases…</span>
        </main>
      }
    >
      <CasesInner />
    </Suspense>
  );
}
