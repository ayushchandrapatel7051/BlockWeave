'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { ArrowLeft, Bell, CircleHelp, Download, Network, Search, Share2, TriangleAlert, RotateCw, Activity } from 'lucide-react';
import type { GraphNode, GraphEdge, GraphLayout, GraphNodeData } from '@/components/graph/GraphCanvas';
import RightPanel from '@/components/panels/RightPanel';
import apiClient from '@/lib/api';
import dynamic from 'next/dynamic';

const GraphCanvas = dynamic(() => import('@/components/graph/GraphCanvas'), {
  ssr: false,
  loading: () => <div className="empty-state">Loading network renderer...</div>,
});

interface BackendGraphNode {
  id: string;
  address: string;
  type: 'root' | 'wallet' | 'contract' | 'vasp' | string;
  depth: number;
  vasp_name?: string | null;
  vasp_type?: string | null;
  on_attribution_path?: boolean;
}
interface BackendGraphEdge {
  id: string;
  source: string;
  target: string;
  tx_hash: string;
  value: number;
  timestamp?: string | null;
  block_number?: number;
  fee?: number;
  status?: string;
  asset?: string;
  on_attribution_path?: boolean;
}
interface AnalysisGraph {
  root?: string;
  nodes?: BackendGraphNode[];
  edges?: BackendGraphEdge[];
  attribution_path?: string[];
  node_count?: number;
  edge_count?: number;
}

interface AnalysisResult {
  status: string;
  analysis_id?: string;
  wallet_address: string;
  chain: string;
  error?: string;
  wallet_info?: { address?: string; balance?: number; tx_count?: number; first_seen?: string; last_active?: string };
  graph?: AnalysisGraph | null;
  attribution?: {
    vasp_name: string; vasp_type: string; confidence_score: number;
    confidence_level: string; hops: number; path: string[];
    deposit_address: string; total_value_traced: number;
  } | null;
  risk_assessment?: {
    risk_score: number; risk_level: string;
    risk_factors?: Array<{ type?: string; score?: number; severity?: string; description?: string }>;
  } | null;
}

const TRACE_STAGES = ['Validating address', 'Fetching transaction history', 'Tracing transaction paths', 'Identifying VASPs', 'Calculating confidence', 'Assessing risk'];
const trunc = (addr: string) => (addr.length > 12 ? `${addr.slice(0, 6)}...${addr.slice(-4)}` : addr);

// Depth-ring layout around the (300, 220) origin used by GraphCanvas's
// force projection. Golden-angle spacing keeps large fan-outs readable.
function ringPosition(depth: number, index: number): { x: number; y: number } {
  const radiusPx = 55 * Math.min(0.9 + depth * 0.7, 4.4);
  const angle = index * 2.399963 + depth * 1.1;
  return { x: 300 + Math.cos(angle) * radiusPx, y: 220 + Math.sin(angle) * radiusPx };
}

// Build the graph from the backend's full transaction graph
// (nodes/edges traced from the blockchain), not just the attribution path.
function buildGraph(result: AnalysisResult): { nodes: GraphNode[]; edges: GraphEdge[] } {
  const backendGraph = result.graph;
  const backendNodes = backendGraph?.nodes ?? [];
  // Pre-compute the set of addresses that lie on the attribution path so we
  // can mark each node/edge with `onPath` for the canvas intro animation +
  // path-focused view.
  const pathAddresses = new Set(
    (result.attribution?.path ?? []).map(a => a.toLowerCase())
  );
  if (backendNodes.length > 0) {
    const risk = result.risk_assessment?.risk_score ?? 0;
    const confidence = result.attribution ? Math.round(result.attribution.confidence_score) : undefined;
    const counters = new Map<number, number>();

    const nodes: GraphNode[] = backendNodes.map(node => {
      const i = counters.get(node.depth) ?? 0;
      counters.set(node.depth, i + 1);
      const isRoot = node.type === 'root';
      const isVasp = node.type === 'vasp' && Boolean(node.vasp_name);
      const type: GraphNodeData['type'] = isRoot ? 'suspect' : isVasp ? 'vasp' : 'intermediary';
      const onPath = node.on_attribution_path === true
        || pathAddresses.has((node.address ?? '').toLowerCase());
      return {
        id: node.id,
        position: ringPosition(node.depth, i),
        data: {
          address: node.address,
          type,
          label: isVasp ? node.vasp_name! : trunc(node.address),
          risk: isRoot ? risk : Math.max(0, risk - node.depth * 10),
          confidence: isVasp ? confidence : undefined,
          balance: isRoot ? result.wallet_info?.balance : undefined,
          onPath,
        },
      };
    });

    const nodeIds = new Set(nodes.map(n => n.id));
    const edges: GraphEdge[] = (backendGraph?.edges ?? [])
      .filter(edge => nodeIds.has(edge.source) && nodeIds.has(edge.target))
      .map(edge => ({
        id: edge.id,
        source: edge.source,
        target: edge.target,
        color: edge.on_attribution_path ? '#57c78a' : edge.source === result.wallet_address?.toLowerCase() ? '#f5a524' : '#4e5966',
        onPath: edge.on_attribution_path === true,
      }));

    return { nodes, edges };
  }

  // Fallback for analyses stored before the full graph was persisted:
  // derive a minimal graph from the attribution path alone.
  const wallet = result.wallet_address;
  const risk = result.risk_assessment?.risk_score ?? 0;
  const path = result.attribution?.path?.length ? result.attribution.path : [wallet];

  const nodes: GraphNode[] = [];
  const edges: GraphEdge[] = [];
  const n = path.length;

  path.forEach((address, i) => {
    const id = `n${i}`;
    const isWallet = i === 0;
    const isVasp = i === n - 1 && n > 1 && Boolean(result.attribution);
    const spread = n > 2 ? 440 / (n - 1) : 240;
    nodes.push({
      id,
      position: { x: n > 2 ? 80 + i * spread : 180 + i * 240, y: 220 + (n > 2 ? Math.sin(i * 1.7) * 80 : 0) },
      data: isWallet
        ? { address, type: 'suspect', label: trunc(address), risk, balance: result.wallet_info?.balance, onPath: true }
        : isVasp
          ? { address, type: 'vasp', label: result.attribution!.vasp_name, confidence: Math.round(result.attribution!.confidence_score), risk: Math.max(0, risk - 30), onPath: true }
          : { address, type: 'intermediary', label: trunc(address), risk: Math.max(5, risk - i * 12), onPath: true },
    });
    if (i > 0) edges.push({ id: `e${i}`, source: `n${i - 1}`, target: id, color: isVasp ? '#57c78a' : i === 1 ? '#f5a524' : '#7a8794', onPath: true });
  });

  return { nodes, edges };
}

function TracingView({ wallet, chain }: { wallet: string; chain: string }) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => { const id = setInterval(() => setElapsed(value => value + 1), 1000); return () => clearInterval(id); }, []);
  const stageIndex = Math.min(Math.floor(elapsed / 7), TRACE_STAGES.length - 1);
  const minutes = Math.floor(elapsed / 60);

  return (
    <div style={{ height: '100%', display: 'grid', placeItems: 'center', padding: 20 }}>
      <div style={{ width: 'min(520px, 90%)' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 22 }}>
          <Activity color="var(--accent)" size={22} className="animate-pulse"/>
          <div>
            <div className="mono" style={{ color: 'var(--accent)', letterSpacing: '.14em', fontSize: 11 }}>AXIOM / NETWORK TRACE</div>
            <div style={{ color: 'var(--ink-2)', marginTop: 4 }}>Tracing the wallet network on {chain}</div>
          </div>
          <span className="mono" style={{ marginLeft: 'auto', color: 'var(--ink-3)', fontSize: 11 }}>{minutes}:{String(elapsed % 60).padStart(2, '0')}</span>
        </div>
        <div className="mono" style={{ color: 'var(--ink-1)', fontSize: 11, marginBottom: 18, overflowWrap: 'anywhere' }}>{wallet}</div>
        <div className="panel" style={{ border: '1px solid var(--line-strong)', borderRadius: 6, padding: 16 }}>
          {TRACE_STAGES.map((name, i) => {
            const status = i < stageIndex ? 'complete' : i === stageIndex ? 'active' : 'pending';
            const color = status === 'complete' ? 'var(--good)' : status === 'active' ? 'var(--accent)' : 'var(--ink-3)';
            return (
              <div key={name} style={{ display: 'flex', alignItems: 'center', gap: 10, margin: '11px 0', color }}>
                <span style={{ width: 7, height: 7, borderRadius: '50%', background: status === 'pending' ? 'var(--ink-3)' : 'currentColor', opacity: status === 'active' ? 1 : 0.7, boxShadow: status === 'active' ? '0 0 8px var(--accent)' : undefined }} />
                <span>{name}{status === 'active' && elapsed > TRACE_STAGES.length * 7 ? ' — still working' : ''}</span>
                {status === 'complete' && <span style={{ marginLeft: 'auto', fontSize: 10 }}>✓</span>}
              </div>
            );
          })}
        </div>
        <div className="mono" style={{ display: 'flex', justifyContent: 'space-between', marginTop: 14, color: 'var(--ink-3)', fontSize: 10 }}>
          <span>DEEP TRACES ON ACTIVE WALLETS CAN TAKE A FEW MINUTES</span>
          <span className="status-live">● POLLING</span>
        </div>
      </div>
    </div>
  );
}

function Header({ id }: { id: string }) {
  return (
    <header className="ax-topbar">
      <Link href="/" className="icon-button" aria-label="Back"><ArrowLeft size={16}/></Link>
      <div className="brand"><Network className="brand-mark"/><span className="brand-name">AXIOM</span><span className="brand-sub mono">SAHYOG · IND-CERT</span></div>
      <span className="mono" style={{ color: 'var(--ink-2)', fontSize: 11 }}>ANALYSIS / {trunc(id)}</span>
      <div className="top-actions" style={{ marginLeft: 'auto' }}>
        <button className="icon-button" aria-label="Search"><Search size={15}/></button>
        <button className="icon-button" aria-label="Alerts"><Bell size={15}/><i className="alert-dot"/></button>
        <button className="icon-button" aria-label="Help"><CircleHelp size={15}/></button>
        <span className="avatar">KI</span>
      </div>
    </header>
  );
}

export default function AnalysisPage({ params }: { params: Promise<{ id: string }> }) {
  const [id, setId] = useState('loading');
  const [selected, setSelected] = useState<GraphNode | null>(null);
  const [layout, setLayout] = useState<GraphLayout>('force');
  const [showLabels, setShowLabels] = useState(true);
  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [phase, setPhase] = useState<'loading' | 'processing' | 'ready' | 'failed'>('loading');
  const [error, setError] = useState('');
  const [rerunning, setRerunning] = useState(false);
  const pollRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => { params.then(p => setId(p.id)); }, [params]);

  const poll = useCallback(async (analysisId: string) => {
    try {
      const data: AnalysisResult = await apiClient.getAnalysisResult(analysisId);
      if (data.status === 'processing') {
        setPhase('processing');
        setResult(prev => prev ?? data);
        pollRef.current = setTimeout(() => poll(analysisId), 2500);
      } else if (data.status === 'failed') {
        setError(data.error || 'Analysis failed');
        setResult(data);
        setPhase('failed');
      } else {
        setResult(data);
        setPhase('ready');
      }
    } catch (err) {
      const status = (err as { response?: { status?: number } })?.response?.status;
      if (status === 404) { setError('Analysis not found. Run a new wallet analysis from the dashboard.'); setPhase('failed'); }
      else { setError('Lost connection to the analysis service — retrying...'); pollRef.current = setTimeout(() => poll(analysisId), 5000); }
    }
  }, []);

  useEffect(() => {
    if (id === 'loading') return;
    poll(id);
    return () => { if (pollRef.current) clearTimeout(pollRef.current); };
  }, [id, poll]);

  const rerun = async () => {
    if (!result?.wallet_address || rerunning) return;
    setRerunning(true);
    try {
      const submitted = await apiClient.analyzeWallet({ wallet_address: result.wallet_address });
      if (submitted?.analysis_id) {
        setPhase('processing'); setError(''); setResult(null);
        pollRef.current = setTimeout(() => poll(submitted.analysis_id), 2000);
      }
    } catch { setError('Could not re-run the analysis — is the backend running?'); }
    setRerunning(false);
  };

  const graph = result && phase === 'ready' ? buildGraph(result) : null;
  const vaspName = phase === 'ready' ? result?.attribution?.vasp_name : undefined;
  const displayWallet = result?.wallet_address ?? id;

  return (
    <div className="ax-app">
      <Header id={id}/>
      <aside className="rail">
        <button className="rail-button active" aria-label="Network"><Network size={16}/></button>
        <div className="rail-spacer"/>
        <button className="rail-button" aria-label="Export"><Download size={16}/></button>
      </aside>
      <main className="workspace">
        <section className="column center-column" style={{ gridColumn: '1 / 3' }}>
          <div className="panel" style={{ height: '100%' }}>
            <div className="panel-header">
              <span className="panel-title">
                <i className="tick">◆</i> Wallet network
                <span className="mono" style={{ color: 'var(--ink-3)', textTransform: 'none', letterSpacing: 0 }}>
                  {result ? trunc(displayWallet) : '—'}
                </span>
                {phase === 'ready' && graph && (
                  <span className="mono" style={{ color: 'var(--ink-3)', textTransform: 'none', letterSpacing: 0 }}>
                    · {graph.nodes.length} nodes · {graph.edges.length} txs
                  </span>
                )}
                {vaspName && (
                  <span className="mono" style={{ color: 'var(--good)', textTransform: 'none', letterSpacing: 0 }}>
                    → {vaspName} · {result!.attribution!.hops} hop{result!.attribution!.hops === 1 ? '' : 's'} · {Math.round(result!.attribution!.confidence_score)}%
                  </span>
                )}
              </span>
              <div>
                <button className={`mini-button ${layout === 'force' ? 'active' : ''}`} onClick={() => setLayout('force')}>Force</button>
                <button className={`mini-button ${layout === 'radial' ? 'active' : ''}`} onClick={() => setLayout('radial')}>Radial</button>
                <button className={`mini-button ${showLabels ? 'active' : ''}`} onClick={() => setShowLabels(value => !value)}>Labels</button>
                <button className="mini-button" aria-label="Export"><Download size={11}/></button>
              </div>
            </div>
            <div style={{ flex: 1, minHeight: 0, position: 'relative' }}>
              {(phase === 'loading' || phase === 'processing') && <TracingView wallet={displayWallet} chain={result?.chain ?? 'ethereum'}/>}
              {phase === 'failed' && (
                <div className="empty-state">
                  <TriangleAlert size={30} color="var(--crit)"/>
                  <div>
                    <strong style={{ display: 'block', marginBottom: 6, maxWidth: 460 }}>{error}</strong>
                    <div style={{ display: 'flex', gap: 8, justifyContent: 'center', marginTop: 8 }}>
                      <button className="btn-primary" onClick={rerun} disabled={rerunning || !result?.wallet_address}><RotateCw size={12}/> Re-run analysis</button>
                      <Link href="/" className="btn-secondary" style={{ textDecoration: 'none' }}>Back to dashboard</Link>
                    </div>
                  </div>
                </div>
              )}
              {phase === 'ready' && graph && (
                graph.nodes.length > 0
                  ? <GraphCanvas nodes={graph.nodes} edges={graph.edges} layout={layout} showLabels={showLabels} onNodeClick={setSelected}/>
                  : <div className="empty-state"><Network size={30} color="var(--ink-3)"/><span>No graph data available for this analysis.</span></div>
              )}
            </div>
          </div>
        </section>
        <section className="column right-column" style={{ gridColumn: '3 / 4' }}>
          <RightPanel selectedNode={selected} analysis={phase === 'ready' ? result : null} phase={phase} vaspFound={Boolean(vaspName)}/>
        </section>
      </main>
      <footer className="status-bar mono">
        <span className={phase === 'failed' ? '' : 'status-live'} style={phase === 'failed' ? { color: 'var(--crit)' } : undefined}>{phase === 'failed' ? '● ERROR' : '● LIVE'}</span>
        <span>{result?.chain?.toUpperCase() ?? 'ETH'}</span>
        <span>TXS {result?.wallet_info?.tx_count ?? '—'}</span>
        <div className="status-right">
          <span>{phase === 'ready' && result?.attribution ? `TRACED ${result.attribution.total_value_traced ?? 0} ETH` : phase.toUpperCase()}</span>
          <span><Share2 size={10}/> READY</span>
        </div>
      </footer>
    </div>
  );
}
