'use client';

import { Suspense, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, ArrowUpRight, BriefcaseBusiness, Globe, Network } from 'lucide-react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { DataSource } from '@/components/layout/DataSource';
import { WorkspaceHeader, WorkspaceMetrics } from '@/components/layout/WorkspaceHeader';
import apiClient, { type CaseRecord, type ProviderDirectory } from '@/lib/api';
import { mapHref, type MapScope } from '@/lib/providers';
import { TIMEFRAMES, isTimeframe, type Timeframe } from '@/lib/timeframe';
import LocationDirectory, { GroupDetails } from './LocationDirectory';
import ProviderCanvas from './ProviderCanvas';
import ProviderDetails from './ProviderDetails';
import { formatVolume, providerNameKey, registryProviders, riskLevels, sampleProviders, summarize, traceProviders, type MapProvider, type MapView, type Measure, type SavedTrace } from './map-data';
import styles from './page.module.css';

type ScopeResult = { trace: SavedTrace | null; record?: CaseRecord };
type Inspector = { type: 'provider' | 'country'; value: string } | { type: 'cluster'; keys: string[] } | null;
const rangeLabels = { all: 'All saved transfers', '15d': 'Last 15 days', '1mo': 'Last 30 days', '1yr': 'Last 365 days', '2yr': 'Last 730 days' };

function changeMapParams(values: Record<string, string | null>) {
  const params = new URLSearchParams(window.location.search);
  for (const [key, value] of Object.entries(values)) {
    if (value) params.set(key, value);
    else params.delete(key);
  }
  window.history.pushState(null, '', params.size ? `/map?${params}` : '/map');
}

function CasePicker() {
  const [open, setOpen] = useState(false);
  const [cases, setCases] = useState<CaseRecord[]>();
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    apiClient.listCases(undefined, controller.signal).then(({ cases }) => {
      if (!controller.signal.aborted) setCases(cases.filter(record => record.primary_analysis_id || record.analysis?.analysis_id));
    }).catch(() => {
      if (!controller.signal.aborted) setFailed(true);
    });
    return () => controller.abort();
  }, [open, attempt]);

  return (
    <details className={styles.casePicker} onToggle={event => setOpen(event.currentTarget.open)}>
      <summary className="btn-secondary"><BriefcaseBusiness size={14} aria-hidden="true" /> Choose case</summary>
      {open && (
        <div className={`panel ${styles.caseMenu}`}>
          <h2>Open a case trace</h2>
          {failed ? <div role="alert"><p>Could not load cases.</p><button className="btn-secondary" onClick={() => { setFailed(false); setAttempt(value => value + 1); }}>Retry</button></div>
            : !cases ? <p role="status">Loading cases…</p>
            : cases.length ? <ul className={styles.caseLinks}>{cases.map(record => (
              <li key={record.id}><Link href={mapHref('case', record.id)} onClick={event => event.currentTarget.closest('details')?.removeAttribute('open')}>
                <span><strong>{record.case_number}</strong><small>{record.title}</small></span><ArrowUpRight size={14} aria-hidden="true" />
              </Link></li>
            ))}</ul>
            : <p>No saved cases have a wallet trace.</p>}
        </div>
      )}
    </details>
  );
}

export default function MapPage() {
  return <Suspense fallback={<main className="workspace-page"><div className="workspace-empty" role="status">Loading provider map…</div></main>}><MapContent /></Suspense>;
}

function MapContent() {
  const params = useSearchParams();
  const caseId = params.get('case');
  const analysisId = params.get('analysis');
  const scope: MapScope | undefined = caseId ? 'case' : analysisId ? 'analysis' : undefined;
  const scopeId = caseId || analysisId || undefined;
  const view = scopeId ? 'trace' : params.get('view') === 'sample' ? 'sample' : 'registry';
  return <MapWorkspace key={scopeId ? `${scope}:${scopeId}` : view} view={view} scope={scope} scopeId={scopeId} />;
}

function MapWorkspace({ view, scope, scopeId }: { view: MapView; scope?: MapScope; scopeId?: string }) {
  const params = useSearchParams();
  const sample = view === 'sample';
  const registry = view === 'registry';
  const [directory, setDirectory] = useState<ProviderDirectory>();
  const [result, setResult] = useState<ScopeResult>();
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [query, setQuery] = useState('');
  const [riskFilter, setRiskFilter] = useState('all');
  const [measure, setMeasure] = useState<Measure>(sample ? 'risk' : registry ? 'providers' : 'volume');
  const [clusterKeys, setClusterKeys] = useState<string[]>([]);
  const inspectorHeading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    if (!registry) return;
    const controller = new AbortController();
    apiClient.listProviders(controller.signal).then(data => {
      if (!controller.signal.aborted) setDirectory(data);
    }).catch(() => {
      if (!controller.signal.aborted) setError('Could not load the provider registry.');
    });
    return () => controller.abort();
  }, [registry, attempt]);

  useEffect(() => {
    if (!scopeId) return;
    const controller = new AbortController();
    async function load(id: string) {
      const record = scope === 'case' ? await apiClient.getCase(id, controller.signal) : undefined;
      const analysisId = record ? record.primary_analysis_id ?? record.analysis?.analysis_id : id;
      const trace: SavedTrace | null = analysisId ? await apiClient.getAnalysisResult(analysisId, controller.signal) : null;
      if (!controller.signal.aborted) setResult({ record, trace });
    }
    load(scopeId).catch((reason: unknown) => {
      if (controller.signal.aborted) return;
      const status = (reason as { response?: { status?: number } }).response?.status;
      setError(status === 400 || status === 404 ? 'This saved case or trace could not be found.' : 'Could not load the saved trace from the analysis service.');
    });
    return () => controller.abort();
  }, [scope, scopeId, attempt]);

  const selectedRange = params.get('timeframe');
  const caseRange = result?.record?.timeframe;
  const timeframe: Timeframe = isTimeframe(selectedRange) ? selectedRange : isTimeframe(caseRange) ? caseRange : 'all';
  const requestedLayer = params.get('layer');
  const layer = registry || requestedLayer === 'density' ? 'density'
    : requestedLayer === 'volume' || !sample ? 'volume' : 'risk';

  const trace = result?.trace;
  const entries = useMemo(() => {
    if (sample) return sampleProviders;
    if (registry) return registryProviders(directory?.providers ?? []);
    return trace?.status === 'completed' ? traceProviders(trace, timeframe) : [];
  }, [sample, registry, directory, trace, timeframe]);
  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return entries.filter(entry => {
      const risk = entry.risk === 'critical' ? 'high' : entry.risk;
      return (riskFilter === 'all' || risk === riskFilter)
        && (!needle || [entry.name, ...(entry.aliases ?? []), entry.location?.country, entry.location?.city].some(text => text?.toLowerCase().includes(needle)));
    });
  }, [entries, query, riskFilter]);

  const providerParam = params.get('provider')?.trim();
  const countryParam = params.get('country');
  const inspector: Inspector = providerParam ? { type: 'provider', value: providerParam }
    : countryParam ? { type: 'country', value: countryParam } : clusterKeys.length ? { type: 'cluster', keys: clusterKeys } : null;
  const legacyProvider = sampleProviders.find(entry => entry.key === providerParam);
  const selected = providerParam ? visible.find(entry => entry.key === providerParam
    || [entry.name, ...(entry.aliases ?? [])].some(name => providerNameKey(name) === providerNameKey(legacyProvider?.name ?? providerParam))) : undefined;
  const grouped = inspector?.type === 'country' ? visible.filter(entry => entry.location?.country === inspector.value)
    : inspector?.type === 'cluster' ? visible.filter(entry => inspector.keys.includes(entry.key)) : [];
  const selectedKeys = useMemo(() => new Set(selected ? [selected.key] : grouped.map(entry => entry.key)), [selected, grouped]);

  function focusInspector() {
    window.requestAnimationFrame(() => {
      inspectorHeading.current?.focus({ preventScroll: true });
      if (window.matchMedia('(max-width: 59.99rem)').matches) inspectorHeading.current?.scrollIntoView({ block: 'start' });
    });
  }

  function selectProvider(provider: MapProvider) {
    setClusterKeys([]);
    changeMapParams({ provider: provider.key, country: null });
    focusInspector();
  }

  function selectCountry(country: string) {
    setClusterKeys([]);
    changeMapParams({ country, provider: null });
    focusInspector();
  }

  function selectMarker(members: MapProvider[]) {
    if (members.length === 1) {
      selectProvider(members[0]);
    } else if (members[0].location && members.every(entry => entry.location?.country === members[0].location?.country)) {
      selectCountry(members[0].location.country);
    } else {
      changeMapParams({ provider: null, country: null });
      setClusterKeys(members.map(entry => entry.key));
      focusInspector();
    }
  }

  function closeInspector() {
    setClusterKeys([]);
    changeMapParams({ provider: null, country: null });
    inspectorHeading.current?.focus({ preventScroll: true });
  }

  function resetFilters() {
    setQuery('');
    setRiskFilter('all');
  }

  const countries = new Set(visible.flatMap(entry => entry.location ? [entry.location.country] : []));
  const highRisk = visible.filter(entry => entry.risk && riskLevels[entry.risk].rank >= 3).length;
  const { transactions, volume } = summarize(visible, sample);
  const mappedVolume = Array.from(countries).reduce((total, country) => total + summarize(visible.filter(entry => entry.location?.country === country), sample).volume, 0);
  const registryWallets = visible.reduce((total, entry) => total + (entry.coverage?.wallets ?? 0), 0);
  const verifiedWallets = visible.reduce((total, entry) => total + (entry.coverage?.verified ?? 0), 0);
  const unmappedProviders = visible.filter(entry => !entry.location).length;
  const graphHref = scope && scopeId ? `/graph?${new URLSearchParams({ [scope]: scopeId, timeframe })}` : null;
  const date = trace?.completed_at ?? trace?.timestamp;
  const traceWallet = trace?.wallet_address;
  const title = selected ? 'Provider details' : grouped.length ? inspector?.type === 'country' ? 'Jurisdiction details' : 'Nearby providers' : 'Ranked jurisdictions';

  return (
    <main className="workspace-page custom-scrollbar">
      <div className={`workspace-content explorer-page ${styles.page}`}>
        <WorkspaceHeader icon={Globe} title="VASP Map" description="Compare activity across jurisdictions and open provider wallets or related investigations."
        />
        <div className={`panel ${styles.scopeBar}`}>
          <div className={styles.segment} role="group" aria-label="Map data scope">
            <Link href="/map" aria-current={registry ? 'page' : undefined}>Provider registry</Link>
            <Link href="/map?view=sample" aria-current={sample ? 'page' : undefined}>Sample directory</Link>
            {view !== 'trace' ? <CasePicker /> : <span aria-current="page">{result?.record?.case_number ?? (scope === 'case' ? 'Case trace' : 'Saved wallet trace')}</span>}
            {traceWallet && <code className={styles.traceWallet} title={traceWallet}>{traceWallet.slice(0, 8)}…{traceWallet.slice(-6)}</code>}
          </div>
          {registry ? (
            <div className={styles.provenance}>
              <DataSource source="VASP address registry" updatedAt={directory?.checked_at} detail="Pins show publicly documented reference locations." />
            </div>
          ) : sample ? (
            <div className={styles.provenance}>
              <DataSource source="Sample provider dataset" sample detail="Illustrative locations, activity, and risk. No reporting period." />
            </div>
          ) : (
            <div className={styles.scopeActions}>
              <CasePicker />
              <select className="themed-select" aria-label="Trace time range" value={timeframe} onChange={event => changeMapParams({ timeframe: event.target.value })}>
                {TIMEFRAMES.map(item => <option key={item.key} value={item.key}>{rangeLabels[item.key]}</option>)}
              </select>
              {graphHref && <Link className="btn-secondary" href={graphHref}><Network size={14} aria-hidden="true" /> Open trace graph</Link>}
            </div>
          )}
        </div>
        {view === 'trace' && (
          <DataSource source="Saved analysis · provider-linked transfers" updatedAt={date} timeLabel="Trace saved" detail="Pins show provider reference locations. Time ranges end at the saved trace. Volume counts ETH in the saved graph." />
        )}
        {registry && (error || !directory) ? (
          <section className={`panel workspace-empty ${styles.scopeEmpty}`} role={error ? 'alert' : 'status'}>
            <strong>{error || 'Loading the provider registry…'}</strong>
            {error && <button className="btn-secondary" onClick={() => { setError(''); setAttempt(value => value + 1); }}>Retry</button>}
          </section>
        ) : view === 'trace' && (error || trace?.status !== 'completed') ? (
          <section className={`panel workspace-empty ${styles.scopeEmpty}`} role={error || trace?.status === 'failed' ? 'alert' : 'status'}>
            <strong>{error || (trace?.status === 'failed' ? 'This trace failed.'
              : trace ? 'This trace is still running.'
              : result ? 'This case has no saved trace.' : 'Loading trace geography…')}</strong>
            {(error || (trace && trace.status !== 'completed')) && <button className="btn-secondary" onClick={() => {
              setError(''); setResult(undefined); setAttempt(value => value + 1);
            }}>Refresh trace</button>}
            {result && !trace && <Link className="btn-secondary" href="/map">Open provider registry</Link>}
          </section>
        ) : (
          <>
            <WorkspaceMetrics metrics={registry ? [
              { label: 'Registered providers', value: visible.length, detail: `${countries.size} ${countries.size === 1 ? 'jurisdiction' : 'jurisdictions'} mapped` },
              { label: 'Registry wallets', value: registryWallets.toLocaleString('en-US') },
              { label: 'Verified registry wallets', value: verifiedWallets.toLocaleString('en-US') },
              { label: 'Unmapped providers', value: unmappedProviders },
            ] : [
              { label: sample ? 'Sample providers' : 'Linked providers', value: visible.length, detail: `${countries.size} ${countries.size === 1 ? 'jurisdiction' : 'jurisdictions'} mapped` },
              { label: sample ? 'Sample transactions' : 'Linked transactions', value: transactions.toLocaleString('en-US') },
              { label: sample ? 'Sample volume' : 'Linked ETH volume', value: formatVolume(volume, sample) },
              sample ? { label: 'High-risk sample providers', value: highRisk, tone: highRisk ? 'crit' : undefined }
                : { label: 'Unmapped providers', value: unmappedProviders },
            ]} />
            <div className={`explorer-grid ${styles.grid}`}>
              <ProviderCanvas entries={visible} selectedKeys={selectedKeys} view={view} layer={layer} setLayer={value => changeMapParams({ layer: value })} onSelect={selectMarker} />
              <aside className={`panel explorer-inspector ${styles.inspector}`} aria-labelledby="location-title">
                <div className="explorer-bar">
                  <h2 id="location-title" className="font-semibold" tabIndex={-1} ref={inspectorHeading}>{title}</h2>
                  {inspector && <button className="mini-button" onClick={closeInspector}><ArrowLeft size={14} aria-hidden="true" /> Rankings</button>}
                </div>
                <div className={`explorer-inspector-content custom-scrollbar ${styles.inspectorBody}`}>
                  {selected ? <ProviderDetails key={selected.key} provider={selected} view={view} />
                    : grouped.length ? <GroupDetails title={inspector?.type === 'country' ? inspector.value : 'Providers in this cluster'} entries={grouped} view={view} totalVolume={inspector?.type === 'country' ? mappedVolume : 0} onSelect={selectProvider} />
                    : (
                      <>
                        {inspector && <p className={styles.unavailable}>This selection is outside the current view.</p>}
                        <LocationDirectory entries={visible} view={view} onProvider={selectProvider} onCountry={selectCountry}
                          query={query} setQuery={setQuery} riskFilter={riskFilter} setRiskFilter={setRiskFilter}
                          measure={measure} setMeasure={setMeasure} resetFilters={resetFilters} />
                      </>
                    )}
                </div>
              </aside>
            </div>
            <div className={styles.coverageNote}>
              <p>{sample ? 'Sample pins show illustrative provider locations.'
                : registry ? 'Each pin shows one reference location for a provider or one of its entities.'
                : 'Pins show provider reference locations. Transfers can appear in more than one jurisdiction total.'}</p>
              <Link href="/knowledge">Knowledge base <ArrowUpRight size={12} aria-hidden="true" /></Link>
            </div>
          </>
        )}
      </div>
    </main>
  );
}
