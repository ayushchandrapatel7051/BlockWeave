'use client';

import { Suspense, useEffect, useState, type FormEvent } from 'react';
import { ArrowUpRight, BriefcaseBusiness, FlaskConical, LoaderCircle, Network, Wallet } from 'lucide-react';
import dynamic from 'next/dynamic';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import AnalysisWorkspace from '@/components/analysis/AnalysisWorkspace';
import { WorkspaceHeader } from '@/components/layout/WorkspaceHeader';
import apiClient, { type CaseRecord } from '@/lib/api';
import { DEFAULT_TIMEFRAME, TIMEFRAMES, isTimeframe, type Timeframe } from '@/lib/timeframe';
import styles from './page.module.css';

const DemoGraph = dynamic(() => import('./DemoGraph'), {
  loading: () => <main className="workspace-page empty-state">Loading sample graph…</main>,
});

function GraphLauncher({ initialWallet, initialTimeframe }: { initialWallet: string; initialTimeframe: Timeframe }) {
  const router = useRouter();
  const [wallet, setWallet] = useState(initialWallet);
  const [timeframe, setTimeframe] = useState(initialTimeframe);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState('');

  async function analyze(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const address = wallet.trim();
    if (starting) return;
    if (!/^0x[a-f\d]{40}$/i.test(address)) {
      setError('Enter a valid Ethereum address with 0x followed by 40 hexadecimal characters.');
      return;
    }

    setStarting(true);
    setError('');
    try {
      const result = await apiClient.analyzeWallet({ wallet_address: address, chain: 'ethereum' });
      if (!result?.analysis_id) throw new Error('Missing analysis ID');
      const query = new URLSearchParams({ analysis: result.analysis_id, timeframe, wallet: address });
      router.push(`/graph?${query}`);
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: unknown } } }).response?.data?.detail;
      setError(typeof detail === 'string' ? detail : 'Could not start the analysis. Retry when the service is available.');
      setStarting(false);
    }
  }

  return (
    <main className="workspace-page custom-scrollbar">
      <div className="workspace-content">
        <WorkspaceHeader icon={Network} title="Wallet Graph" description="Trace Ethereum transfers, inspect counterparties, and pin transactions to a case." />
        <div className={styles.launcher}>
          <section className={`panel ${styles.entry}`} aria-labelledby="wallet-entry-title">
            <div className={styles.icon}><Wallet size={20} /></div>
            <div>
              <h2 id="wallet-entry-title">Analyze a wallet</h2>
              <p>Build a transaction graph for an Ethereum mainnet address.</p>
            </div>
            <form className={styles.form} onSubmit={analyze}>
              <label>
                <span>Wallet address</span>
                <input type="text" className="themed-input mono" value={wallet} onChange={event => setWallet(event.target.value)} placeholder="0x…" autoComplete="off" spellCheck={false} required aria-invalid={Boolean(error)} aria-describedby={error ? 'graph-input-error' : undefined} disabled={starting} />
              </label>
              <label>
                <span>Time range</span>
                <select className="themed-select" value={timeframe} onChange={event => { if (isTimeframe(event.target.value)) setTimeframe(event.target.value); }} disabled={starting}>
                  {TIMEFRAMES.map(range => <option key={range.key} value={range.key}>{range.key === 'all' ? 'All transfers' : `Last ${range.label}`}</option>)}
                </select>
              </label>
              <button className="btn-primary" type="submit" disabled={starting}>
                {starting ? <LoaderCircle size={15} className="animate-spin" /> : <Network size={15} />}
                {starting ? 'Starting trace…' : 'Trace wallet'}
              </button>
            </form>
            {error && <p role="alert" id="graph-input-error" className={styles.error}>{error}</p>}
          </section>
          <div className={styles.routes}>
            <Link className={`panel ${styles.route}`} href="/cases">
              <div className={styles.icon}><BriefcaseBusiness size={17} /></div>
              <div><h2>Open a case</h2><p>Resume the saved graph and add evidence.</p></div>
              <ArrowUpRight size={16} aria-hidden="true" />
            </Link>
            <Link className={`panel ${styles.route}`} href="/graph?demo=1">
              <div className={styles.icon}><FlaskConical size={17} /></div>
              <div><h2>Explore the sample graph</h2><p>Try the graph controls with example transfers.</p></div>
              <ArrowUpRight size={16} aria-hidden="true" />
            </Link>
          </div>
        </div>
      </div>
    </main>
  );
}

function CaseGraph({ caseId }: { caseId: string }) {
  const [record, setRecord] = useState<CaseRecord | null>(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    apiClient.getCase(caseId).then(value => {
      if (active) setRecord(value);
    }).catch((err: unknown) => {
      if (!active) return;
      const status = (err as { response?: { status?: number } }).response?.status;
      setError(status === 404 || status === 400 ? 'Case not found.' : 'Could not reach the case service.');
    });
    return () => { active = false; };
  }, [caseId, attempt]);

  const analysisId = record?.primary_analysis_id ?? record?.analysis?.analysis_id;
  if (record && analysisId) return <AnalysisWorkspace id={analysisId} caseRecord={record} graphMode />;

  return (
    <main className="workspace-page custom-scrollbar">
      <div className="workspace-content">
        <WorkspaceHeader icon={Network} title="Wallet Graph" />
        <div className="panel workspace-empty p-8" role={error ? 'alert' : 'status'}>
          {error ? <strong>{error}</strong> : record ? <strong>This case has no linked wallet analysis.</strong> : <span>Opening case graph…</span>}
          {(error || record) && (
            <div className="workspace-actions">
              <Link className="btn-secondary" href={record ? `/cases/${record.id}` : '/cases'}>Back to {record ? 'case' : 'cases'}</Link>
              {error === 'Could not reach the case service.' && <button type="button" className="btn-primary" onClick={() => { setError(''); setAttempt(value => value + 1); }}>Retry</button>}
            </div>
          )}
        </div>
      </div>
    </main>
  );
}

function GraphContent() {
  const params = useSearchParams();
  const caseId = params.get('case');
  const analysisId = params.get('analysis');
  const wallet = params.get('wallet') ?? '';
  const candidate = params.get('timeframe');
  const timeframe = isTimeframe(candidate) ? candidate : DEFAULT_TIMEFRAME;

  if (caseId) return <CaseGraph key={caseId} caseId={caseId} />;
  if (analysisId) return <AnalysisWorkspace key={analysisId} id={analysisId} graphMode />;
  if (params.get('demo') === '1') return <DemoGraph />;
  return <GraphLauncher key={`${wallet}:${timeframe}`} initialWallet={wallet} initialTimeframe={timeframe} />;
}

export default function GraphPage() {
  return (
    <Suspense fallback={<main className="workspace-page empty-state">Opening wallet graph…</main>}>
      <GraphContent />
    </Suspense>
  );
}
