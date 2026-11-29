'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Cpu,
  Database,
  HardDrive,
  Layers,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import apiClient, {
  type AnomalyWalletRow,
  type BigDataStatusResponse,
  type ClassificationWalletRow,
  type MLEvaluationResponse,
  type SparkJobRecord,
  type TransactionAnalyticsSummary,
  type WalletClustersResponse,
  type WalletMLIntelligence,
} from '@/lib/api';

type SectionTab = 'analytics' | 'wallet' | 'performance' | 'distributed';

function formatBytes(bytes: number | undefined | null): string {
  if (!bytes || bytes <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let val = bytes;
  let i = 0;
  while (val >= 1024 && i < units.length - 1) {
    val /= 1024;
    i += 1;
  }
  return `${val.toFixed(i === 0 ? 0 : 2)} ${units[i]}`;
}

function truncAddr(addr: string): string {
  if (!addr || addr.length <= 16) return addr || '—';
  return `${addr.slice(0, 8)}...${addr.slice(-6)}`;
}

function categoryColor(cat: string | null | undefined): string {
  const c = (cat || '').toLowerCase();
  if (c === 'high risk') return 'var(--crit)';
  if (c === 'suspicious') return 'var(--warn)';
  if (c === 'normal') return 'var(--good)';
  return 'var(--ink-2)';
}

function jobStatusClass(status: string): string {
  if (status === 'completed') return 'status-chip status-active';
  if (status === 'failed') return 'status-chip status-critical';
  return 'status-chip status-closed';
}

export default function BigDataMLPage() {
  const [tab, setTab] = useState<SectionTab>('analytics');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  // Real backend payloads
  const [clusterStatus, setClusterStatus] = useState<BigDataStatusResponse | null>(null);
  const [analytics, setAnalytics] = useState<TransactionAnalyticsSummary | null>(null);
  const [anomalies, setAnomalies] = useState<AnomalyWalletRow[]>([]);
  const [anomalyMeta, setAnomalyMeta] = useState<{ algorithm: string | null; version: string | null }>({
    algorithm: null,
    version: null,
  });
  const [classifications, setClassifications] = useState<ClassificationWalletRow[]>([]);
  const [clusters, setClusters] = useState<WalletClustersResponse | null>(null);
  const [evaluation, setEvaluation] = useState<MLEvaluationResponse | null>(null);
  const [jobs, setJobs] = useState<SparkJobRecord[]>([]);

  // Interactive controls
  const [networkFilter, setNetworkFilter] = useState<string>('');
  const [walletQuery, setWalletQuery] = useState('');
  const [walletNetwork, setWalletNetwork] = useState('ethereum');
  const [walletIntel, setWalletIntel] = useState<WalletMLIntelligence | null>(null);
  const [walletLoading, setWalletLoading] = useState(false);
  const [walletError, setWalletError] = useState<string | null>(null);
  const [submittingJob, setSubmittingJob] = useState(false);

  const loadAll = useCallback(async () => {
    try {
      setError(null);
      const netParam = networkFilter || undefined;
      const [st, an, anom, clf, clu, ev, jb] = await Promise.allSettled([
        apiClient.getBigDataStatus(),
        apiClient.getBigDataAnalytics({ network: netParam }),
        apiClient.getBigDataAnomalies({ network: netParam, limit: 30 }),
        apiClient.getBigDataClassifications({ network: netParam, limit: 30 }),
        apiClient.getBigDataClusters(netParam),
        apiClient.getBigDataEvaluation(),
        apiClient.listBigDataJobs(25),
      ]);

      if (st.status === 'fulfilled') setClusterStatus(st.value);
      if (an.status === 'fulfilled') setAnalytics(an.value);
      if (anom.status === 'fulfilled') {
        setAnomalies(anom.value.wallets || []);
        setAnomalyMeta({ algorithm: anom.value.algorithm, version: anom.value.model_version });
      }
      if (clf.status === 'fulfilled') setClassifications(clf.value.wallets || []);
      if (clu.status === 'fulfilled') setClusters(clu.value);
      if (ev.status === 'fulfilled') setEvaluation(ev.value);
      if (jb.status === 'fulfilled') setJobs(jb.value.jobs || []);

      if (st.status === 'rejected' && an.status === 'rejected') {
        setError('Unable to connect to Big Data & ML backend API. Verify FastAPI is running on port 8000.');
      }
    } finally {
      setLoading(false);
    }
  }, [networkFilter]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  // Poll automatically while any Spark job is queued or running
  const hasActiveJob = useMemo(
    () => jobs.some((j) => j.status === 'queued' || j.status === 'running'),
    [jobs]
  );

  useEffect(() => {
    if (!hasActiveJob) return;
    const id = setInterval(() => {
      loadAll();
    }, 3000);
    return () => clearInterval(id);
  }, [hasActiveJob, loadAll]);

  const triggerJob = async (
    jobType:
      | 'full_pipeline'
      | 'transaction_analytics'
      | 'wallet_aggregation'
      | 'ml_training'
      | 'batch_scoring'
      | 'benchmark',
    extra?: { ingest_sample_dataset?: boolean; retrain_models?: boolean }
  ) => {
    try {
      setSubmittingJob(true);
      setError(null);
      const res = await apiClient.startBigDataJob({
        job_type: jobType,
        network: networkFilter || null,
        ingest_sample_dataset: extra?.ingest_sample_dataset ?? false,
        retrain_models: extra?.retrain_models ?? false,
        run_benchmark: true,
      });
      setStatusMessage(`Submitted ${jobType} job (${res.job_id.slice(0, 8)}...) — executing asynchronously in Spark.`);
      await loadAll();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to submit Spark job';
      setError(msg);
    } finally {
      setSubmittingJob(false);
    }
  };

  const inspectWallet = async (address?: string, net?: string) => {
    const targetAddr = (address ?? walletQuery).trim();
    const targetNet = (net ?? walletNetwork).trim().toLowerCase();
    if (!targetAddr) return;
    setWalletQuery(targetAddr);
    setWalletNetwork(targetNet);
    setWalletLoading(true);
    setWalletError(null);
    try {
      const data = await apiClient.getWalletBigDataIntelligence(targetAddr, targetNet);
      setWalletIntel(data);
      setTab('wallet');
    } catch (err: unknown) {
      setWalletIntel(null);
      setWalletError(err instanceof Error ? err.message : 'Failed to retrieve wallet intelligence');
    } finally {
      setWalletLoading(false);
    }
  };

  const latestJob = jobs[0] ?? null;

  // Build ROC series merged across compared models for Recharts
  const rocSeriesData = useMemo(() => {
    const comp = evaluation?.supervised?.model_comparison ?? [];
    const bestWithRoc = comp.find((m) => m.roc_curve && m.roc_curve.length > 0);
    if (!bestWithRoc || !bestWithRoc.roc_curve) return [];
    return bestWithRoc.roc_curve.map((pt) => ({
      fpr: pt.fpr,
      tpr: pt.tpr,
      baseline: pt.fpr,
    }));
  }, [evaluation]);

  // Build cumulative dataset growth series from real ingestion batches
  const growthSeries = useMemo(() => {
    const batches = analytics?.ingestion_batches ?? [];
    let cumulative = 0;
    return batches.map((b, idx) => {
      cumulative += b.new_records_ingested || 0;
      return {
        batch: `#${idx + 1}`,
        newRecords: b.new_records_ingested || 0,
        cumulative,
        duration: b.duration_seconds || 0,
      };
    });
  }, [analytics]);

  return (
    <main
      className="workspace"
      style={{
        gridColumn: '2',
        gridRow: '2',
        display: 'flex',
        flexDirection: 'column',
        overflowY: 'auto',
        background: 'var(--bg-0)',
      }}
    >
      {/* Header Bar */}
      <div style={{ padding: '20px 28px', borderBottom: '1px solid var(--line)', background: 'var(--bg-1)' }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '16px' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '4px' }}>
              <Cpu size={20} color="var(--accent)" />
              <h1 style={{ fontSize: '22px', fontWeight: 600, color: 'var(--ink-0)', margin: 0 }}>
                Big Data &amp; ML Intelligence
              </h1>
              <span className="chain mono">HADOOP HDFS · APACHE SPARK · MLLIB</span>
            </div>
            <p style={{ fontSize: '12px', color: 'var(--ink-2)', margin: 0 }}>
              Distributed blockchain transaction analytics, wallet anomaly detection, supervised classification, and behavioural clustering
            </p>
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '8px' }}>
            <select
              className="themed-select mono"
              style={{ height: '32px', fontSize: '11px' }}
              value={networkFilter}
              onChange={(e) => setNetworkFilter(e.target.value)}
              aria-label="Filter network"
            >
              <option value="">ALL NETWORKS</option>
              <option value="ethereum">ETHEREUM</option>
              <option value="bitcoin">BITCOIN</option>
              <option value="tron">TRON</option>
              <option value="bnb">BNB CHAIN</option>
              <option value="polygon">POLYGON</option>
            </select>

            <button
              className="mini-button"
              style={{ height: '32px', display: 'inline-flex', alignItems: 'center', gap: '6px' }}
              onClick={() => loadAll()}
              disabled={loading}
            >
              <RefreshCw size={12} /> Refresh
            </button>

            <button
              className="btn-primary"
              style={{ height: '32px', fontSize: '12px', display: 'inline-flex', alignItems: 'center', gap: '6px' }}
              onClick={() => triggerJob('full_pipeline', { ingest_sample_dataset: true })}
              disabled={submittingJob}
            >
              <Play size={13} /> {submittingJob ? 'Submitting...' : 'Run Full Spark Pipeline'}
            </button>
          </div>
        </div>

        {/* Live Infrastructure Strip */}
        <div
          className="mono"
          style={{
            marginTop: '14px',
            display: 'flex',
            flexWrap: 'wrap',
            gap: '16px',
            fontSize: '11px',
            color: 'var(--ink-2)',
            padding: '8px 12px',
            background: 'var(--bg-2)',
            border: '1px solid var(--line)',
            borderRadius: '5px',
          }}
        >
          <span>
            HDFS:{' '}
            <b style={{ color: clusterStatus?.hdfs.hdfs_connected ? 'var(--good)' : 'var(--warn)' }}>
              {clusterStatus?.hdfs.hdfs_connected ? 'CONNECTED' : 'LOCAL FALLBACK'}
            </b>{' '}
            ({clusterStatus?.hdfs.storage_backend ?? 'unknown'})
          </span>
          <span>
            SPARK MASTER:{' '}
            <b style={{ color: 'var(--info)' }}>
              {clusterStatus?.spark.active_master || clusterStatus?.spark.configured_master || '—'}
            </b>
          </span>
          <span>
            LATEST JOB:{' '}
            <b style={{ color: latestJob?.status === 'failed' ? 'var(--crit)' : latestJob?.status === 'completed' ? 'var(--good)' : 'var(--accent)' }}>
              {latestJob ? `${latestJob.job_type} (${latestJob.status.toUpperCase()})` : 'NONE'}
            </b>
          </span>
          <span>
            REGISTERED MODELS:{' '}
            <b style={{ color: 'var(--ink-0)' }}>
              {Object.keys(clusterStatus?.models?.models ?? {}).length}
            </b>
          </span>
        </div>

        {statusMessage && (
          <div
            className="mono"
            style={{
              marginTop: '10px',
              padding: '8px 12px',
              background: 'rgba(107,163,255,0.1)',
              border: '1px solid var(--info)',
              borderRadius: '4px',
              color: 'var(--info)',
              fontSize: '11px',
            }}
          >
            {statusMessage}
          </div>
        )}

        {error && (
          <div
            className="mono"
            style={{
              marginTop: '10px',
              padding: '8px 12px',
              background: 'rgba(239,76,76,0.12)',
              border: '1px solid var(--crit)',
              borderRadius: '4px',
              color: 'var(--crit)',
              fontSize: '11px',
            }}
          >
            {error}
          </div>
        )}

        {/* Section Tabs */}
        <div style={{ display: 'flex', gap: '8px', marginTop: '16px' }}>
          {(
            [
              { id: 'analytics', label: 'Transaction Analytics', Icon: Database },
              { id: 'wallet', label: 'Wallet Intelligence', Icon: ShieldAlert },
              { id: 'performance', label: 'ML Model Performance', Icon: BarChart3 },
              { id: 'distributed', label: 'Distributed Processing', Icon: Layers },
            ] as const
          ).map(({ id, label, Icon }) => (
            <button
              key={id}
              className={`mini-button ${tab === id ? 'active' : ''}`}
              style={{ height: '32px', padding: '0 12px', display: 'inline-flex', alignItems: 'center', gap: '6px' }}
              onClick={() => setTab(id)}
            >
              <Icon size={13} />
              {label}
            </button>
          ))}
        </div>
      </div>

      {/* Main Content */}
      <div style={{ padding: '24px 28px', display: 'flex', flexDirection: 'column', gap: '20px' }}>
        {/* ================= 1. TRANSACTION ANALYTICS ================= */}
        {tab === 'analytics' && (
          <>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(5, minmax(0, 1fr))', gap: '12px' }}>
              <div className="panel" style={{ padding: '16px', border: '1px solid var(--line)', borderRadius: '6px' }}>
                <div className="metric-label">TRANSACTIONS PROCESSED</div>
                <div className="metric-value mono">{(analytics?.total_transactions ?? 0).toLocaleString()}</div>
                <div style={{ fontSize: '11px', color: 'var(--ink-2)' }}>
                  Throughput: {analytics?.throughput_tx_per_sec?.toLocaleString() ?? 0} tx/s
                </div>
              </div>
              <div className="panel" style={{ padding: '16px', border: '1px solid var(--line)', borderRadius: '6px' }}>
                <div className="metric-label">WALLETS ANALYSED</div>
                <div className="metric-value mono">{(analytics?.unique_wallets ?? 0).toLocaleString()}</div>
                <div style={{ fontSize: '11px', color: 'var(--ink-2)' }}>
                  Distinct senders &amp; receivers
                </div>
              </div>
              <div className="panel" style={{ padding: '16px', border: '1px solid var(--line)', borderRadius: '6px' }}>
                <div className="metric-label">PARQUET DATASET SIZE</div>
                <div className="metric-value mono">{formatBytes(analytics?.dataset_bytes)}</div>
                <div style={{ fontSize: '11px', color: 'var(--ink-2)' }}>
                  {analytics?.dataset_files ?? 0} file(s) · {analytics?.storage_backend ?? '—'}
                </div>
              </div>
              <div className="panel" style={{ padding: '16px', border: '1px solid var(--line)', borderRadius: '6px' }}>
                <div className="metric-label">SPARK PROCESSING TIME</div>
                <div className="metric-value mono">{analytics?.processing_duration_seconds?.toFixed(2) ?? '0.00'}s</div>
                <div style={{ fontSize: '11px', color: 'var(--ink-2)' }}>
                  Last analytics run
                </div>
              </div>
              <div className="panel" style={{ padding: '16px', border: '1px solid var(--line)', borderRadius: '6px' }}>
                <div className="metric-label">SPARK JOB STATUS</div>
                <div
                  className="metric-value mono"
                  style={{
                    fontSize: '18px',
                    marginTop: '10px',
                    color: hasActiveJob ? 'var(--accent)' : latestJob?.status === 'failed' ? 'var(--crit)' : 'var(--good)',
                  }}
                >
                  {hasActiveJob ? 'RUNNING' : latestJob ? latestJob.status.toUpperCase() : 'IDLE'}
                </div>
                <div style={{ fontSize: '11px', color: 'var(--ink-2)' }}>
                  {latestJob ? latestJob.job_type : 'No jobs run yet'}
                </div>
              </div>
            </div>

            {!analytics || analytics.total_transactions === 0 ? (
              <div className="panel" style={{ padding: '32px', border: '1px solid var(--line)', borderRadius: '6px', textAlign: 'center' }}>
                <HardDrive size={28} color="var(--ink-3)" style={{ margin: '0 auto 10px' }} />
                <div style={{ color: 'var(--ink-0)', fontWeight: 600, marginBottom: '6px' }}>
                  No transactions ingested into HDFS Parquet yet
                </div>
                <p style={{ color: 'var(--ink-2)', fontSize: '12px', maxWidth: '520px', margin: '0 auto 16px' }}>
                  Click &ldquo;Run Full Spark Pipeline&rdquo; above to ingest the sample multi-chain transaction dataset, run Spark distributed analytics, extract wallet behavioural features, train &amp; evaluate MLlib models, and score wallets.
                </p>
              </div>
            ) : (
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px' }}>
                <div className="panel" style={{ padding: '16px', border: '1px solid var(--line)', borderRadius: '6px' }}>
                  <div className="panel-title" style={{ marginBottom: '12px' }}>
                    <Activity size={14} color="var(--accent)" /> Transactions by Network (Spark Aggregated)
                  </div>
                  <div style={{ width: '100%', height: 260 }}>
                    <ResponsiveContainer>
                      <BarChart data={analytics.networks}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#232b34" />
                        <XAxis dataKey="network" stroke="#7a8794" fontSize={11} />
                        <YAxis stroke="#7a8794" fontSize={11} />
                        <Tooltip contentStyle={{ background: '#151a20', border: '1px solid #2d3844', fontSize: 12 }} />
                        <Legend />
                        <Bar dataKey="tx_count" name="Transactions" fill="#f5a524" radius={[4, 4, 0, 0]} />
                        <Bar dataKey="unique_senders" name="Unique Senders" fill="#6ba3ff" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div className="panel" style={{ padding: '16px', border: '1px solid var(--line)', borderRadius: '6px' }}>
                  <div className="panel-title" style={{ marginBottom: '12px' }}>
                    <Sparkles size={14} color="var(--info)" /> Hourly Activity Distribution (UTC)
                  </div>
                  <div style={{ width: '100%', height: 260 }}>
                    <ResponsiveContainer>
                      <LineChart data={analytics.hourly_distribution}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#232b34" />
                        <XAxis dataKey="hour_utc" stroke="#7a8794" fontSize={11} />
                        <YAxis stroke="#7a8794" fontSize={11} />
                        <Tooltip contentStyle={{ background: '#151a20', border: '1px solid #2d3844', fontSize: 12 }} />
                        <Line type="monotone" dataKey="tx_count" name="Tx Count" stroke="#57c78a" strokeWidth={2} dot={false} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </div>
            )}
          </>
        )}

        {/* ================= 2. WALLET INTELLIGENCE ================= */}
        {tab === 'wallet' && (
          <>
            {/* Wallet Search Bar */}
            <div className="panel" style={{ padding: '16px', border: '1px solid var(--line)', borderRadius: '6px' }}>
              <div style={{ display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' }}>
                <select
                  className="themed-select mono"
                  value={walletNetwork}
                  onChange={(e) => setWalletNetwork(e.target.value)}
                >
                  <option value="ethereum">ethereum</option>
                  <option value="bitcoin">bitcoin</option>
                  <option value="tron">tron</option>
                  <option value="bnb">bnb</option>
                  <option value="polygon">polygon</option>
                </select>
                <input
                  className="themed-input mono"
                  style={{ flex: 1, minWidth: '280px' }}
                  placeholder="Enter wallet address to inspect Spark ML anomaly score, category, features & cluster..."
                  value={walletQuery}
                  onChange={(e) => setWalletQuery(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && inspectWallet()}
                />
                <button className="btn-primary" onClick={() => inspectWallet()} disabled={walletLoading}>
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                    <Search size={14} /> {walletLoading ? 'Inspecting...' : 'Inspect Wallet'}
                  </span>
                </button>
              </div>
              {walletError && (
                <div className="mono" style={{ marginTop: '8px', color: 'var(--crit)', fontSize: '11px' }}>
                  {walletError}
                </div>
              )}
            </div>

            {/* Selected Wallet Intelligence Detail */}
            {walletIntel && (
              <div className="panel" style={{ padding: '18px', border: '1px solid var(--line-strong)', borderRadius: '6px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
                  <div>
                    <div className="panel-title">WALLET ML INTELLIGENCE REPORT</div>
                    <div className="mono" style={{ fontSize: '12px', color: 'var(--ink-0)', marginTop: '4px' }}>
                      {walletIntel.wallet_address} ({walletIntel.network})
                    </div>
                  </div>
                  <span className="chain mono">{walletIntel.source}</span>
                </div>

                {!walletIntel.available ? (
                  <div style={{ color: 'var(--ink-2)', fontSize: '12px' }}>{walletIntel.message}</div>
                ) : (
                  <>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: '12px', marginBottom: '16px' }}>
                      <div style={{ padding: '12px', background: 'var(--bg-2)', border: '1px solid var(--line)', borderRadius: '5px' }}>
                        <div className="metric-label">ANOMALY SCORE</div>
                        <div
                          className="metric-value mono"
                          style={{
                            color:
                              (walletIntel.anomaly_detection?.anomaly_score ?? 0) >= 70
                                ? 'var(--crit)'
                                : (walletIntel.anomaly_detection?.anomaly_score ?? 0) >= 45
                                ? 'var(--warn)'
                                : 'var(--good)',
                          }}
                        >
                          {walletIntel.anomaly_detection?.anomaly_score ?? '—'}
                          <span style={{ fontSize: '12px', color: 'var(--ink-2)' }}>/100</span>
                        </div>
                        <div className="mono" style={{ fontSize: '10px', color: 'var(--ink-2)' }}>
                          {walletIntel.anomaly_detection?.algorithm}
                        </div>
                      </div>

                      <div style={{ padding: '12px', background: 'var(--bg-2)', border: '1px solid var(--line)', borderRadius: '5px' }}>
                        <div className="metric-label">PREDICTED CATEGORY</div>
                        <div
                          className="metric-value"
                          style={{ fontSize: '20px', color: categoryColor(walletIntel.classification?.predicted_category) }}
                        >
                          {walletIntel.classification?.predicted_category ?? 'Unclassified'}
                        </div>
                        <div className="mono" style={{ fontSize: '10px', color: 'var(--ink-2)' }}>
                          P(risk): {walletIntel.classification?.risk_probability !== null && walletIntel.classification?.risk_probability !== undefined
                            ? `${(walletIntel.classification.risk_probability * 100).toFixed(1)}%`
                            : '—'} · {walletIntel.classification?.algorithm ?? '—'}
                        </div>
                      </div>

                      <div style={{ padding: '12px', background: 'var(--bg-2)', border: '1px solid var(--line)', borderRadius: '5px' }}>
                        <div className="metric-label">BEHAVIOURAL CLUSTER</div>
                        <div className="metric-value mono" style={{ fontSize: '20px', color: 'var(--info)' }}>
                          {walletIntel.clustering?.cluster_id !== null && walletIntel.clustering?.cluster_id !== undefined
                            ? `Cluster #${walletIntel.clustering.cluster_id}`
                            : '—'}
                        </div>
                        <div style={{ fontSize: '10px', color: 'var(--ink-2)' }}>
                          {walletIntel.clustering?.cluster_label ?? '—'}
                        </div>
                      </div>

                      <div style={{ padding: '12px', background: 'var(--bg-2)', border: '1px solid var(--line)', borderRadius: '5px' }}>
                        <div className="metric-label">VASP ATTRIBUTION (SEPARATE)</div>
                        <div className="metric-value" style={{ fontSize: '18px', color: 'var(--ink-0)' }}>
                          {walletIntel.graph_vasp_context?.vasp_name ?? 'No VASP Match'}
                        </div>
                        <div className="mono" style={{ fontSize: '10px', color: 'var(--ink-2)' }}>
                          VASP Confidence:{' '}
                          {walletIntel.graph_vasp_context?.vasp_attribution_confidence !== null &&
                          walletIntel.graph_vasp_context?.vasp_attribution_confidence !== undefined
                            ? `${walletIntel.graph_vasp_context.vasp_attribution_confidence}%`
                            : 'N/A'}
                        </div>
                      </div>
                    </div>

                    {/* Separation & Non-Ownership Policy Banner */}
                    <div
                      style={{
                        padding: '10px 12px',
                        background: 'rgba(245,165,36,0.08)',
                        border: '1px solid rgba(245,165,36,0.35)',
                        borderRadius: '4px',
                        fontSize: '11px',
                        color: 'var(--ink-1)',
                        marginBottom: '14px',
                      }}
                    >
                      <strong style={{ color: 'var(--accent)' }}>Analytical Boundary:</strong>{' '}
                      {walletIntel.graph_vasp_context?.separation_policy}{' '}
                      {walletIntel.clustering?.disclaimer}
                    </div>

                    {/* Suspicious Patterns */}
                    <div style={{ marginBottom: '14px' }}>
                      <div className="metric-label" style={{ marginBottom: '6px' }}>SUSPICIOUS TRANSACTION PATTERNS</div>
                      {(walletIntel.anomaly_detection?.suspicious_patterns ?? []).length === 0 ? (
                        <div style={{ fontSize: '12px', color: 'var(--ink-2)' }}>
                          No extreme behavioural deviations flagged relative to the fitted population.
                        </div>
                      ) : (
                        <ul style={{ margin: 0, paddingLeft: '18px', color: 'var(--warn)', fontSize: '12px', display: 'grid', gap: '4px' }}>
                          {walletIntel.anomaly_detection?.suspicious_patterns.map((pat, i) => (
                            <li key={i}>{pat}</li>
                          ))}
                        </ul>
                      )}
                    </div>

                    {/* Behavioural Features Grid */}
                    <div>
                      <div className="metric-label" style={{ marginBottom: '8px' }}>SPARK-EXTRACTED BEHAVIOURAL FEATURES</div>
                      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: '8px' }}>
                        {Object.entries(walletIntel.behavioural_features ?? {}).map(([k, v]) => (
                          <div key={k} style={{ padding: '8px 10px', background: 'var(--bg-2)', border: '1px solid var(--line)', borderRadius: '4px' }}>
                            <div className="mono" style={{ fontSize: '10px', color: 'var(--ink-2)' }}>{k}</div>
                            <div className="mono" style={{ fontSize: '12px', color: 'var(--ink-0)', fontWeight: 600 }}>
                              {typeof v === 'number' ? Number(v).toLocaleString(undefined, { maximumFractionDigits: 4 }) : String(v ?? '—')}
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  </>
                )}
              </div>
            )}

            {/* Anomalies & Clusters Grid */}
            <div style={{ display: 'grid', gridTemplateColumns: '1.4fr 1fr', gap: '16px' }}>
              <div className="panel" style={{ border: '1px solid var(--line)', borderRadius: '6px', overflow: 'hidden' }}>
                <div className="panel-header">
                  <div className="panel-title">
                    <AlertTriangle size={13} color="var(--warn)" /> Top Anomalous &amp; Classified Wallets ({anomalies.length})
                  </div>
                  <span className="mono" style={{ fontSize: '10px', color: 'var(--ink-2)' }}>
                    {anomalyMeta.algorithm ?? '—'}
                  </span>
                </div>
                <div style={{ overflowX: 'auto' }}>
                  {anomalies.length === 0 ? (
                    <div className="empty-state">No scored wallets yet. Run the Spark pipeline to score ingested wallets.</div>
                  ) : (
                    <table className="cases-table mono">
                      <thead>
                        <tr>
                          <th>Wallet</th>
                          <th>Net</th>
                          <th>Anomaly</th>
                          <th>Category</th>
                          <th>Cluster</th>
                          <th>Txs</th>
                          <th>Volume</th>
                        </tr>
                      </thead>
                      <tbody>
                        {anomalies.slice(0, 15).map((row) => (
                          <tr
                            key={`${row.network}-${row.wallet_address}`}
                            style={{ cursor: 'pointer' }}
                            onClick={() => inspectWallet(row.wallet_address, row.network)}
                          >
                            <td style={{ color: 'var(--info)' }}>{truncAddr(row.wallet_address)}</td>
                            <td><span className="chain">{row.network.toUpperCase()}</span></td>
                            <td style={{ color: row.is_anomalous ? 'var(--crit)' : 'var(--ink-0)', fontWeight: 600 }}>
                              {row.anomaly_score !== null ? `${row.anomaly_score}` : '—'}
                            </td>
                            <td style={{ color: categoryColor(row.predicted_category) }}>
                              {row.predicted_category ?? '—'}
                            </td>
                            <td>{row.cluster_id !== null ? `#${row.cluster_id}` : '—'}</td>
                            <td>{row.total_tx_count ?? 0}</td>
                            <td>{row.total_volume?.toFixed(3)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </div>
              </div>

              <div className="panel" style={{ border: '1px solid var(--line)', borderRadius: '6px', overflow: 'hidden' }}>
                <div className="panel-header">
                  <div className="panel-title">
                    <Layers size={13} color="var(--info)" /> Behavioural Wallet Clusters (K-Means)
                  </div>
                  <span className="mono" style={{ fontSize: '10px', color: 'var(--ink-2)' }}>
                    Silhouette: {clusters?.silhouette_score ?? '—'}
                  </span>
                </div>
                <div style={{ padding: '12px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
                  {!clusters?.available ? (
                    <div className="empty-state">Clustering model not trained yet.</div>
                  ) : (
                    <>
                      <div style={{ fontSize: '11px', color: 'var(--ink-2)', padding: '8px', background: 'var(--bg-2)', borderRadius: '4px' }}>
                        {clusters.disclaimer}
                      </div>
                      {clusters.clusters.map((c) => (
                        <div key={c.cluster_id} style={{ padding: '10px', background: 'var(--bg-2)', border: '1px solid var(--line)', borderRadius: '5px' }}>
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                            <strong style={{ color: 'var(--ink-0)', fontSize: '12px' }}>
                              Cluster #{c.cluster_id}: {c.label}
                            </strong>
                            <span className="chain mono">{c.wallet_count} wallets</span>
                          </div>
                          <div className="mono" style={{ fontSize: '10px', color: 'var(--ink-2)', marginTop: '6px', display: 'flex', gap: '12px', flexWrap: 'wrap' }}>
                            <span>Avg Txs: {c.avg_tx_count}</span>
                            <span>Avg Vol: {c.avg_volume}</span>
                            <span>Counterparties: {c.avg_counterparties}</span>
                            <span>Suspicious Ratio: {(c.avg_suspicious_ratio * 100).toFixed(1)}%</span>
                          </div>
                        </div>
                      ))}
                    </>
                  )}
                </div>
              </div>
            </div>

            {classifications.length > 0 && (
              <div className="panel" style={{ border: '1px solid var(--line)', borderRadius: '6px', overflow: 'hidden' }}>
                <div className="panel-header">
                  <div className="panel-title">Supervised Wallet Classifications ({classifications.length})</div>
                </div>
                <div style={{ overflowX: 'auto' }}>
                  <table className="cases-table mono">
                    <thead>
                      <tr>
                        <th>Wallet</th>
                        <th>Network</th>
                        <th>Predicted Category</th>
                        <th>Risk Probability</th>
                        <th>Anomaly Score</th>
                        <th>Counterparties</th>
                      </tr>
                    </thead>
                    <tbody>
                      {classifications.slice(0, 12).map((row) => (
                        <tr
                          key={`clf-${row.network}-${row.wallet_address}`}
                          style={{ cursor: 'pointer' }}
                          onClick={() => inspectWallet(row.wallet_address, row.network)}
                        >
                          <td style={{ color: 'var(--info)' }}>{truncAddr(row.wallet_address)}</td>
                          <td>{row.network}</td>
                          <td style={{ color: categoryColor(row.predicted_category), fontWeight: 600 }}>
                            {row.predicted_category ?? '—'}
                          </td>
                          <td>
                            {row.risk_probability !== null ? `${(row.risk_probability * 100).toFixed(1)}%` : '—'}
                          </td>
                          <td>{row.anomaly_score ?? '—'}</td>
                          <td>{row.unique_counterparties ?? 0}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </>
        )}

        {/* ================= 3. ML MODEL PERFORMANCE ================= */}
        {tab === 'performance' && (
          <>
            {!evaluation?.available ? (
              <div className="panel" style={{ padding: '28px', border: '1px solid var(--line)', borderRadius: '6px', textAlign: 'center' }}>
                <div style={{ color: 'var(--ink-0)', fontWeight: 600, marginBottom: '8px' }}>
                  No measured ML evaluation report available yet
                </div>
                <p style={{ color: 'var(--ink-2)', fontSize: '12px', marginBottom: '16px' }}>
                  Train and evaluate Random Forest, Logistic Regression, and Gradient-Boosted Trees on the genuine labelled Ethereum dataset using Spark MLlib.
                </p>
                <button className="btn-primary" onClick={() => triggerJob('ml_training')} disabled={submittingJob}>
                  Train &amp; Evaluate Spark MLlib Models
                </button>
              </div>
            ) : (
              <>
                <div className="panel" style={{ padding: '14px 16px', border: '1px solid var(--line)', borderRadius: '6px' }}>
                  <div className="mono" style={{ fontSize: '11px', color: 'var(--ink-1)', display: 'flex', flexWrap: 'wrap', gap: '16px' }}>
                    <span>DATASET: <b style={{ color: 'var(--accent)' }}>{evaluation.dataset_provenance}</b></span>
                    <span>TRAIN / TEST: <b>{evaluation.supervised?.train_samples} / {evaluation.supervised?.test_samples}</b></span>
                    <span>BEST MODEL: <b style={{ color: 'var(--good)' }}>{evaluation.supervised?.best_algorithm}</b></span>
                    <span>EVALUATED AT: <b>{evaluation.generated_at}</b></span>
                  </div>
                </div>

                {/* Model Comparison Table + Bar Chart */}
                <div style={{ display: 'grid', gridTemplateColumns: '1.2fr 1fr', gap: '16px' }}>
                  <div className="panel" style={{ border: '1px solid var(--line)', borderRadius: '6px', overflow: 'hidden' }}>
                    <div className="panel-header">
                      <div className="panel-title">Spark MLlib Model Comparison (Measured Holdout)</div>
                    </div>
                    <table className="cases-table mono">
                      <thead>
                        <tr>
                          <th>Algorithm</th>
                          <th>Accuracy</th>
                          <th>Precision</th>
                          <th>Recall</th>
                          <th>F1</th>
                          <th>ROC-AUC</th>
                          <th>Train (s)</th>
                          <th>Inf (ms/w)</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(evaluation.supervised?.model_comparison ?? []).map((m) => (
                          <tr key={m.algorithm}>
                            <td style={{ color: m.algorithm === evaluation.supervised?.best_algorithm ? 'var(--accent)' : 'var(--ink-0)', fontWeight: 600 }}>
                              {m.algorithm}
                            </td>
                            <td>{(m.accuracy * 100).toFixed(1)}%</td>
                            <td>{(m.precision * 100).toFixed(1)}%</td>
                            <td>{(m.recall * 100).toFixed(1)}%</td>
                            <td style={{ color: 'var(--good)', fontWeight: 600 }}>{(m.f1_score * 100).toFixed(1)}%</td>
                            <td>{m.roc_auc !== null ? m.roc_auc.toFixed(4) : '—'}</td>
                            <td>{m.training_time_seconds.toFixed(2)}s</td>
                            <td>{m.inference_ms_per_wallet.toFixed(2)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  <div className="panel" style={{ padding: '16px', border: '1px solid var(--line)', borderRadius: '6px' }}>
                    <div className="panel-title" style={{ marginBottom: '10px' }}>Metrics Visual Comparison</div>
                    <div style={{ width: '100%', height: 240 }}>
                      <ResponsiveContainer>
                        <BarChart data={evaluation.supervised?.model_comparison ?? []}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#232b34" />
                          <XAxis dataKey="algorithm" stroke="#7a8794" fontSize={10} />
                          <YAxis domain={[0, 1]} stroke="#7a8794" fontSize={11} />
                          <Tooltip contentStyle={{ background: '#151a20', border: '1px solid #2d3844', fontSize: 12 }} />
                          <Legend />
                          <Bar dataKey="accuracy" name="Accuracy" fill="#f5a524" />
                          <Bar dataKey="precision" name="Precision" fill="#6ba3ff" />
                          <Bar dataKey="recall" name="Recall" fill="#57c78a" />
                          <Bar dataKey="f1_score" name="F1-Score" fill="#c084fc" />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                </div>

                {/* Confusion Matrix + ROC Curve + Anomaly Detection Eval */}
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '16px' }}>
                  {/* Confusion Matrix */}
                  <div className="panel" style={{ padding: '16px', border: '1px solid var(--line)', borderRadius: '6px' }}>
                    <div className="panel-title" style={{ marginBottom: '12px' }}>
                      Confusion Matrix ({evaluation.supervised?.best_algorithm})
                    </div>
                    {evaluation.supervised?.best_metrics?.confusion_matrix && (
                      <table className="cases-table mono" style={{ textAlign: 'center' }}>
                        <thead>
                          <tr>
                            <th>Actual \ Pred</th>
                            {(evaluation.supervised.best_metrics.class_labels ?? ['0', '1']).map((lbl) => (
                              <th key={lbl} style={{ textAlign: 'center' }}>{lbl}</th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {evaluation.supervised.best_metrics.confusion_matrix.map((row, rIdx) => (
                            <tr key={rIdx}>
                              <td style={{ fontWeight: 600 }}>
                                {evaluation.supervised?.best_metrics.class_labels?.[rIdx] ?? rIdx}
                              </td>
                              {row.map((val, cIdx) => (
                                <td
                                  key={cIdx}
                                  style={{
                                    textAlign: 'center',
                                    fontWeight: 700,
                                    color: rIdx === cIdx ? 'var(--good)' : val > 0 ? 'var(--crit)' : 'var(--ink-2)',
                                    background: rIdx === cIdx ? 'rgba(87,199,138,0.12)' : 'transparent',
                                  }}
                                >
                                  {val}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </div>

                  {/* ROC Curve */}
                  <div className="panel" style={{ padding: '16px', border: '1px solid var(--line)', borderRadius: '6px' }}>
                    <div className="panel-title" style={{ marginBottom: '10px' }}>
                      ROC Curve (Best Model AUC: {evaluation.supervised?.best_metrics?.roc_auc?.toFixed(3) ?? '—'})
                    </div>
                    {rocSeriesData.length === 0 ? (
                      <div className="empty-state">ROC curve unavailable for this model configuration.</div>
                    ) : (
                      <div style={{ width: '100%', height: 220 }}>
                        <ResponsiveContainer>
                          <LineChart data={rocSeriesData}>
                            <CartesianGrid strokeDasharray="3 3" stroke="#232b34" />
                            <XAxis dataKey="fpr" type="number" domain={[0, 1]} stroke="#7a8794" fontSize={10} />
                            <YAxis domain={[0, 1]} stroke="#7a8794" fontSize={10} />
                            <Tooltip contentStyle={{ background: '#151a20', border: '1px solid #2d3844', fontSize: 11 }} />
                            <Line type="monotone" dataKey="tpr" name="TPR" stroke="#f5a524" strokeWidth={2} dot={false} />
                            <Line type="linear" dataKey="baseline" name="Random" stroke="#4e5966" strokeDasharray="4 4" dot={false} />
                          </LineChart>
                        </ResponsiveContainer>
                      </div>
                    )}
                  </div>

                  {/* Anomaly Evaluation */}
                  <div className="panel" style={{ padding: '16px', border: '1px solid var(--line)', borderRadius: '6px' }}>
                    <div className="panel-title" style={{ marginBottom: '12px' }}>
                      Anomaly Detection Evaluation (Labelled Test)
                    </div>
                    <div className="mono" style={{ display: 'flex', flexDirection: 'column', gap: '10px', fontSize: '11px' }}>
                      {evaluation.anomaly_detection?.spark_kmeans_distance_evaluation && (
                        <div style={{ padding: '10px', background: 'var(--bg-2)', border: '1px solid var(--line)', borderRadius: '4px' }}>
                          <div style={{ color: 'var(--accent)', fontWeight: 600, marginBottom: '4px' }}>
                            Spark MLlib K-Means Distance
                          </div>
                          <div>ROC-AUC: <b>{evaluation.anomaly_detection.spark_kmeans_distance_evaluation.roc_auc ?? '—'}</b></div>
                          <div>PR-AUC: <b>{evaluation.anomaly_detection.spark_kmeans_distance_evaluation.pr_auc ?? '—'}</b></div>
                          <div>
                            Precision / Recall / F1:{' '}
                            <b>
                              {evaluation.anomaly_detection.spark_kmeans_distance_evaluation.precision} /{' '}
                              {evaluation.anomaly_detection.spark_kmeans_distance_evaluation.recall} /{' '}
                              {evaluation.anomaly_detection.spark_kmeans_distance_evaluation.f1_score}
                            </b>
                          </div>
                        </div>
                      )}
                      {evaluation.anomaly_detection?.isolation_forest_comparison && (
                        <div style={{ padding: '10px', background: 'var(--bg-2)', border: '1px solid var(--line)', borderRadius: '4px' }}>
                          <div style={{ color: 'var(--info)', fontWeight: 600, marginBottom: '4px' }}>
                            scikit-learn Isolation Forest (Comparison)
                          </div>
                          <div>ROC-AUC: <b>{evaluation.anomaly_detection.isolation_forest_comparison.roc_auc ?? '—'}</b></div>
                          <div>PR-AUC: <b>{evaluation.anomaly_detection.isolation_forest_comparison.pr_auc ?? '—'}</b></div>
                          <div>
                            Precision / Recall / F1:{' '}
                            <b>
                              {evaluation.anomaly_detection.isolation_forest_comparison.precision} /{' '}
                              {evaluation.anomaly_detection.isolation_forest_comparison.recall} /{' '}
                              {evaluation.anomaly_detection.isolation_forest_comparison.f1_score}
                            </b>
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              </>
            )}
          </>
        )}

        {/* ================= 4. DISTRIBUTED PROCESSING ================= */}
        {tab === 'distributed' && (
          <>
            {/* Job Trigger Controls */}
            <div className="panel" style={{ padding: '16px', border: '1px solid var(--line)', borderRadius: '6px' }}>
              <div className="panel-title" style={{ marginBottom: '12px' }}>Submit Asynchronous Apache Spark Jobs</div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                <button className="btn-primary" style={{ height: '32px', fontSize: '12px' }} disabled={submittingJob} onClick={() => triggerJob('full_pipeline', { ingest_sample_dataset: true })}>
                  Full Pipeline + Sample Ingest
                </button>
                <button className="mini-button" style={{ height: '32px' }} disabled={submittingJob} onClick={() => triggerJob('transaction_analytics')}>
                  Transaction Analytics Job
                </button>
                <button className="mini-button" style={{ height: '32px' }} disabled={submittingJob} onClick={() => triggerJob('wallet_aggregation')}>
                  Wallet Feature Aggregation
                </button>
                <button className="mini-button" style={{ height: '32px' }} disabled={submittingJob} onClick={() => triggerJob('ml_training')}>
                  Train &amp; Evaluate Spark MLlib
                </button>
                <button className="mini-button" style={{ height: '32px' }} disabled={submittingJob} onClick={() => triggerJob('batch_scoring')}>
                  Batch Wallet Scoring
                </button>
                <button className="mini-button" style={{ height: '32px' }} disabled={submittingJob} onClick={() => triggerJob('benchmark')}>
                  Python vs Spark Benchmark
                </button>
              </div>
            </div>

            {/* Spark Job Execution Table */}
            <div className="panel" style={{ border: '1px solid var(--line)', borderRadius: '6px', overflow: 'hidden' }}>
              <div className="panel-header">
                <div className="panel-title">Spark Job Execution History ({jobs.length})</div>
                {hasActiveJob && <span className="mono" style={{ color: 'var(--accent)', fontSize: '11px' }}>● Polling live every 3s</span>}
              </div>
              {jobs.length === 0 ? (
                <div className="empty-state">No Spark jobs executed yet.</div>
              ) : (
                <div style={{ overflowX: 'auto' }}>
                  <table className="cases-table mono">
                    <thead>
                      <tr>
                        <th>Job ID</th>
                        <th>Type</th>
                        <th>Status</th>
                        <th>Records</th>
                        <th>Duration</th>
                        <th>Progress / Error</th>
                        <th>Submitted</th>
                      </tr>
                    </thead>
                    <tbody>
                      {jobs.map((j) => (
                        <tr key={j.job_id}>
                          <td>{j.job_id.slice(0, 8)}</td>
                          <td style={{ color: 'var(--ink-0)' }}>{j.job_type}</td>
                          <td><span className={jobStatusClass(j.status)}>{j.status.toUpperCase()}</span></td>
                          <td>{(j.records_processed ?? 0).toLocaleString()}</td>
                          <td>{j.duration_seconds !== null ? `${j.duration_seconds.toFixed(2)}s` : '—'}</td>
                          <td style={{ color: j.error_message ? 'var(--crit)' : 'var(--ink-2)', maxWidth: '320px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                            {j.error_message || j.progress_message || '—'}
                          </td>
                          <td>{j.created_at ? j.created_at.slice(0, 19).replace('T', ' ') : '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {/* Dataset Growth + Python vs Spark Benchmark */}
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px' }}>
              <div className="panel" style={{ padding: '16px', border: '1px solid var(--line)', borderRadius: '6px' }}>
                <div className="panel-title" style={{ marginBottom: '10px' }}>Incremental Dataset Growth Analytics</div>
                {growthSeries.length === 0 ? (
                  <div className="empty-state">No ingestion batches recorded yet.</div>
                ) : (
                  <div style={{ width: '100%', height: 240 }}>
                    <ResponsiveContainer>
                      <LineChart data={growthSeries}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#232b34" />
                        <XAxis dataKey="batch" stroke="#7a8794" fontSize={11} />
                        <YAxis stroke="#7a8794" fontSize={11} />
                        <Tooltip contentStyle={{ background: '#151a20', border: '1px solid #2d3844', fontSize: 12 }} />
                        <Legend />
                        <Line type="monotone" dataKey="cumulative" name="Cumulative Stored Txs" stroke="#57c78a" strokeWidth={2} />
                        <Line type="monotone" dataKey="newRecords" name="New Txs in Batch" stroke="#f5a524" strokeWidth={2} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>

              <div className="panel" style={{ padding: '16px', border: '1px solid var(--line)', borderRadius: '6px' }}>
                <div className="panel-title" style={{ marginBottom: '10px' }}>
                  Measured Benchmark: Python vs Apache Spark
                </div>
                {!evaluation?.benchmark?.measured_runs?.length ? (
                  <div className="empty-state">Run the Python vs Spark Benchmark job to view measured runtimes.</div>
                ) : (
                  <>
                    <div style={{ width: '100%', height: 210 }}>
                      <ResponsiveContainer>
                        <LineChart data={evaluation.benchmark.measured_runs}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#232b34" />
                          <XAxis dataKey="dataset_size_tx" stroke="#7a8794" fontSize={11} />
                          <YAxis stroke="#7a8794" fontSize={11} unit="s" />
                          <Tooltip contentStyle={{ background: '#151a20', border: '1px solid #2d3844', fontSize: 12 }} />
                          <Legend />
                          <Line type="monotone" dataKey="python_seconds" name="Python (s)" stroke="#6ba3ff" strokeWidth={2} />
                          <Line type="monotone" dataKey="spark_seconds" name="Spark (s)" stroke="#f5a524" strokeWidth={2} />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                    <div style={{ marginTop: '10px', fontSize: '11px', color: 'var(--ink-2)' }}>
                      <b style={{ color: 'var(--ink-1)' }}>Theoretical vs Measured Note:</b>{' '}
                      {evaluation.benchmark.theoretical_scalability_notes}
                    </div>
                  </>
                )}
              </div>
            </div>
          </>
        )}
      </div>
    </main>
  );
}
