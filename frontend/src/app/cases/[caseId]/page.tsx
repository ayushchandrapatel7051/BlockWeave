'use client';

import Link from 'next/link';
import { useParams } from 'next/navigation';
import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { isAxiosError } from 'axios';
import { Activity, ArrowLeft, ArrowRight, Briefcase, ClipboardList, Download, FileText, Globe, Network, Pin, RefreshCw } from 'lucide-react';
import { WorkspaceHeader, WorkspaceMetrics } from '@/components/layout/WorkspaceHeader';
import apiClient, { type CaseRecord } from '@/lib/api';
import type { CaseActivity, CaseWorkspace, EvidenceActivity } from '@/lib/case-workspace';
import { mapHref } from '@/lib/providers';
import { isTimeframe } from '@/lib/timeframe';

const statusLabels = {
  open: 'Active',
  investigation: 'In progress',
  closed: 'Closed',
} satisfies Record<CaseRecord['status'], string>;

const utcDate = new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'UTC' });

function formattedDate(value: string | null) {
  return value ? `${utcDate.format(new Date(value))} UTC` : 'Unknown date';
}

function errorMessage(error: unknown, fallback: string) {
  if (isAxiosError(error) && typeof error.response?.data?.detail === 'string') return error.response.data.detail;
  return fallback;
}

function noteRequestId() {
  const randomWords = crypto.getRandomValues(new Uint32Array(4));
  return Array.from(randomWords, word => word.toString(16).padStart(8, '0')).join('');
}

function workspaceGraph(record: CaseRecord) {
  if (!record.primary_analysis_id && !record.analysis?.analysis_id) return null;
  const query = new URLSearchParams({ case: record.id });
  if (isTimeframe(record.timeframe)) query.set('timeframe', record.timeframe);
  return `/graph?${query}`;
}

function downloadDraft(workspace: CaseWorkspace) {
  const href = URL.createObjectURL(new Blob([workspace.report_draft], { type: 'text/plain;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = href;
  link.download = `${workspace.case.case_number}-report-draft.txt`;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(href), 1000);
}

function PanelHeading({ id, children, actions }: { id: string; children: ReactNode; actions?: ReactNode }) {
  return <div className="explorer-bar flex-wrap gap-2"><h2 id={id} className="flex items-center gap-2 font-semibold">{children}</h2>{actions}</div>;
}

function activityLabel(event: CaseActivity) {
  switch (event.kind) {
    case 'created': return 'Case opened';
    case 'note': return 'Analyst note added';
    case 'evidence': return 'Transaction pinned';
    case 'status': return `Status changed from ${(event.detail.from && statusLabels[event.detail.from]) || 'Unknown'} to ${statusLabels[event.detail.to]}`;
  }
}

function PinnedTransaction({ event }: { event: EvidenceActivity }) {
  const source = event.detail.source === 'graph_index' ? 'Graph index for legacy analysis' : 'Saved wallet analysis';
  return (
    <li className="rounded-md border border-line bg-bg-1 p-4">
      <p className="mono break-all text-xs font-semibold text-accent">{event.detail.tx_hash}</p>
      <p className="mt-1 text-xs text-ink-2">{event.detail.chain} · Pinned {formattedDate(event.created_at)}</p>
      <p className="mt-1 text-xs text-ink-2">Source · {source}</p>
      <ul className="mt-3 space-y-2">
        {event.detail.transfers.map((transfer, index) => (
          <li key={index} className="grid gap-1 rounded border border-line bg-bg-0 p-2 text-xs">
            <span className="mono break-all text-ink-1">{transfer.source ?? 'Unknown sender'} → {transfer.target ?? 'Unknown recipient'}</span>
            <span className="text-ink-2">{transfer.value != null ? `${transfer.value} ${transfer.asset ?? ''}`.trim() : 'Unknown amount'} · {formattedDate(transfer.timestamp)}</span>
          </li>
        ))}
      </ul>
    </li>
  );
}

function InvestigationWorkspace({ caseId }: { caseId: string }) {
  const [workspace, setWorkspace] = useState<CaseWorkspace | null>(null);
  const [loadError, setLoadError] = useState('');
  const [actionError, setActionError] = useState('');
  const [actionNotice, setActionNotice] = useState('');
  const [pending, setPending] = useState<'note' | 'status' | null>(null);
  const [note, setNote] = useState('');
  const noteRequest = useRef<{ body: string; id: string } | null>(null);
  const loadVersion = useRef(0);
  const hasLoaded = workspace !== null;

  const load = useCallback(async (signal?: AbortSignal) => {
    const version = ++loadVersion.current;
    setLoadError('');
    try {
      const result = await apiClient.getCaseWorkspace(caseId, signal);
      if (!signal?.aborted && version === loadVersion.current) setWorkspace(result);
    } catch (error) {
      if (!signal?.aborted && version === loadVersion.current) setLoadError(errorMessage(error, 'Could not load the case workspace.'));
    }
  }, [caseId]);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => {
      controller.abort();
      loadVersion.current += 1;
    };
  }, [load]);

  useEffect(() => {
    if (hasLoaded && window.location.hash === '#report-draft') {
      document.getElementById('report-draft')?.scrollIntoView();
    }
  }, [hasLoaded]);

  async function addNote(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const body = note.trim();
    if (!body || pending) return;
    setPending('note');
    setActionError('');
    setActionNotice('');
    try {
      const request = noteRequest.current?.body === body ? noteRequest.current : { body, id: noteRequestId() };
      noteRequest.current = request;
      await apiClient.addCaseNote(caseId, request.body, request.id);
      noteRequest.current = null;
      setNote('');
      setActionNotice('Analyst note saved.');
      await load();
    } catch (error) {
      setActionError(errorMessage(error, 'Could not save the analyst note.'));
    } finally {
      setPending(null);
    }
  }

  async function updateStatus(status: CaseRecord['status']) {
    if (pending || status === workspace?.case.status) return;
    setPending('status');
    setActionError('');
    setActionNotice('');
    try {
      await apiClient.updateCaseStatus(caseId, status);
      setActionNotice(`Case status changed to ${statusLabels[status]}.`);
      await load();
    } catch (error) {
      setActionError(errorMessage(error, 'Could not update the case status.'));
    } finally {
      setPending(null);
    }
  }

  const record = workspace?.case;
  const graphHref = record ? workspaceGraph(record) : null;
  const notes = workspace?.activity.filter(event => event.kind === 'note') ?? [];
  const evidence = workspace?.activity.filter(event => event.kind === 'evidence') ?? [];

  return (
    <main className="workspace-page custom-scrollbar">
      <div className="workspace-content">
        <Link href="/cases" className="mb-4 inline-flex items-center gap-2 text-sm text-ink-2 hover:text-accent">
          <ArrowLeft size={14} aria-hidden="true" /> Cases
        </Link>
        <WorkspaceHeader
          icon={Briefcase}
          title={record?.title ?? 'Case workspace'}
          description={record?.case_number}
          actions={record && graphHref && <>
            <Link className="btn-secondary" href={mapHref('case', record.id, isTimeframe(record.timeframe) ? record.timeframe : undefined)}><Globe size={15} aria-hidden="true" /> Provider map</Link>
            <Link className="btn-primary" href={graphHref}><Network size={15} aria-hidden="true" /> Open transaction graph</Link>
          </>}
        />

        {loadError && (
          <div className="panel flex flex-wrap items-center justify-between gap-3 p-4">
            <p className="text-sm text-crit" role="alert">{loadError}</p>
            <button type="button" className="btn-secondary" onClick={() => void load()}><RefreshCw size={14} aria-hidden="true" /> Retry</button>
          </div>
        )}
        {actionError && <p className="panel p-4 text-sm text-crit" role="alert">{actionError}</p>}
        <span role="status" className="sr-only">{actionNotice}</span>
        {!workspace && !loadError && <p className="panel p-5 text-sm text-ink-2" role="status">Loading case workspace…</p>}
        {workspace && record && (
            <>
              <WorkspaceMetrics metrics={[
                { label: 'Status', value: statusLabels[record.status] ?? 'Unknown', tone: record.status === 'closed' ? 'good' : 'info' },
                { label: 'Case priority', value: <span className="capitalize">{record.priority || 'Unassigned'}</span>, tone: record.priority === 'critical' ? 'crit' : 'warn' },
                { label: 'Pinned transactions', value: evidence.length },
                { label: 'Analyst notes', value: notes.length },
              ]} />
              <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_325px]">
                <div className="grid min-w-0 gap-4">
                  <section className="panel overflow-hidden" aria-labelledby="case-notes">
                    <PanelHeading id="case-notes"><ClipboardList size={16} aria-hidden="true" /> Analyst notes</PanelHeading>
                    <div className="space-y-4 p-4 sm:p-5">
                      <form className="grid justify-items-start gap-3" onSubmit={addNote}>
                        <label htmlFor="case-note-input" className="text-sm font-medium">New note</label>
                        <textarea id="case-note-input" className="w-full resize-y rounded-md border border-line bg-bg-0 p-3 text-sm outline-none focus:border-accent" rows={3}
                          placeholder="Record an observation, decision, or follow-up…" maxLength={4000} value={note}
                          disabled={pending === 'note'} onChange={event => setNote(event.target.value)} />
                        <button className="btn-primary" type="submit" disabled={!note.trim() || pending !== null}>
                          {pending === 'note' ? 'Saving note…' : 'Save note'}
                        </button>
                      </form>
                      {notes.length > 0 && <ul className="space-y-3">{notes.map(event => (
                        <li key={event.id} className="rounded-md border border-line bg-bg-1 p-4">
                          <time className="mono text-xs text-ink-2" dateTime={event.created_at ?? undefined}>{formattedDate(event.created_at)}</time>
                          <p className="mt-2 whitespace-pre-wrap break-words text-sm text-ink-1">{event.detail.body}</p>
                        </li>
                      ))}</ul>}
                    </div>
                  </section>
                  <section className="panel overflow-hidden" aria-labelledby="case-evidence">
                    <PanelHeading id="case-evidence" actions={graphHref && <Link className="btn-secondary" href={graphHref}>
                      Find transactions <ArrowRight size={14} aria-hidden="true" />
                    </Link>}><Pin size={16} aria-hidden="true" /> Pinned transactions</PanelHeading>
                    <div className="space-y-3 p-4 sm:p-5">
                      {evidence.length === 0 ? <p className="text-sm text-ink-2">{graphHref
                        ? 'Select an entity in the transaction graph and pin a transfer to keep it with this case.'
                        : 'Transaction evidence requires a linked wallet analysis.'}</p>
                        : <ul className="space-y-3">{evidence.map(event => <PinnedTransaction key={event.id} event={event} />)}</ul>}
                    </div>
                  </section>
                  <section className="panel overflow-hidden" aria-labelledby="report-draft">
                    <PanelHeading id="report-draft" actions={<button type="button" className="btn-secondary" onClick={() => downloadDraft(workspace)}>
                      <Download size={14} aria-hidden="true" /> Download draft
                    </button>}><FileText size={16} aria-hidden="true" /> Report draft</PanelHeading>
                    <div className="space-y-3 p-4 sm:p-5">
                      <p className="text-xs text-ink-2">Generated from case details, pinned transactions, and analyst notes.</p>
                      <pre className="mono max-h-[28rem] overflow-y-auto whitespace-pre-wrap break-words rounded-md border border-line bg-bg-0 p-4 text-xs leading-relaxed text-ink-1" tabIndex={0} aria-label="Report preview">{workspace.report_draft}</pre>
                    </div>
                  </section>
                </div>
                <aside className="grid min-w-0 content-start gap-4" aria-label="Case details and activity">
                  <section className="panel overflow-hidden" aria-labelledby="case-details">
                    <PanelHeading id="case-details"><Briefcase size={16} aria-hidden="true" /> Case details</PanelHeading>
                    <div className="space-y-3 p-4">
                      <div className="grid gap-1.5">
                        <label htmlFor="case-status" className="text-xs font-medium text-ink-2">Change status</label>
                        <select id="case-status" className="themed-select w-full" value={record.status ?? ''}
                          disabled={pending !== null} onChange={event => void updateStatus(event.target.value as CaseRecord['status'])}>
                          {!record.status && <option value="" disabled>Unknown status</option>}
                          {Object.entries(statusLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                        </select>
                      </div>
                      <dl className="explorer-facts">
                        <div><dt>Owner</dt><dd>{record.owner_name ?? 'Unassigned'}</dd></div>
                        <div><dt>Wallet</dt><dd className="mono">{record.wallet_address ?? 'Unavailable'}</dd></div>
                        <div><dt>Network</dt><dd className="capitalize">{record.chain ?? 'Unavailable'}</dd></div>
                        <div><dt>Risk score</dt><dd>{record.analysis?.risk_score != null ? `${record.analysis.risk_score}/100` : 'Unavailable'}</dd></div>
                        <div><dt>Updated</dt><dd>{formattedDate(record.updated_at)}</dd></div>
                      </dl>
                    </div>
                  </section>
                  <section className="panel overflow-hidden" aria-labelledby="case-activity">
                    <PanelHeading id="case-activity"><Activity size={16} aria-hidden="true" /> Activity</PanelHeading>
                    <ol className="max-h-96 space-y-4 overflow-y-auto p-4" aria-label="Case activity timeline">
                      {workspace.activity.map(event => <li key={event.id} className="border-l-2 border-line pl-3">
                        <p className="text-sm font-medium">{activityLabel(event)}</p>
                        <time className="mono text-xs text-ink-2" dateTime={event.created_at ?? undefined}>{formattedDate(event.created_at)}</time>
                      </li>)}
                    </ol>
                  </section>
                </aside>
              </div>
            </>
        )}
      </div>
    </main>
  );
}

export default function CaseWorkspacePage() {
  const { caseId } = useParams<{ caseId: string }>();
  return <InvestigationWorkspace key={caseId} caseId={caseId} />;
}
