'use client';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { ArrowLeft, Bell, CircleHelp, Download, Network, Search, Share2, TriangleAlert, RotateCw, Activity } from 'lucide-react';
import type { GraphNode, GraphEdge, GraphLayout, GraphNodeData } from '@/components/graph/GraphCanvas';
import RightPanel from '@/components/panels/RightPanel';
import apiClient from '@/lib/api';
import dynamic from 'next/dynamic';
import { DEFAULT_TIMEFRAME, TIMEFRAMES, isTimeframe, timeframeCutoff, type Timeframe } from '@/lib/timeframe';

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

// World-space constants — also used by GraphCanvas to position the camera.
// Origin is the suspect (root). y grows downward to match the canvas texture
// coordinates used by the existing force layout in GraphCanvas.
const WORLD_ORIGIN_X = 300;
const WORLD_ORIGIN_Y = 220;

// Minimum on-screen separation between nodes (in world units, before the
// forcePosition camera scale of 1/55 px). Below 18px of arc length the node
// sprites start to visibly overlap.
const MIN_ARC_PX = 18;

// Position the index-th node of a depth layer. The layer may need one or
// more concentric rings when the layer's population exceeds the first ring's
// capacity. Ring capacity is derived from the layer's circumference divided
// by MIN_ARC_PX — never compresses more nodes than it has circumference for.
function positionInDepth(index: number, depth: number): { x: number; y: number } {
  if (depth === 0) {
    return { x: WORLD_ORIGIN_X, y: WORLD_ORIGIN_Y };
  }
  const baselineRadius = 60 + depth * 70;
  const ringWidth = 55;
  // First-ring capacity (smallest). Slightly conservative.
  const firstCapacity = Math.max(8, Math.floor((2 * Math.PI * baselineRadius) / MIN_ARC_PX));
  const ringIndex = Math.floor(index / Math.max(firstCapacity, 1));
  const indexInRing = index - ringIndex * firstCapacity;
  const radius = baselineRadius + ringIndex * ringWidth;
  // Offset each successive ring rotationally so its slots fall between the
  // previous ring's slots — better packing when a layer spans >1 ring.
  const ringOffset = ringIndex * 0.5;
  const angle = (indexInRing / Math.max(firstCapacity, 1)) * Math.PI * 2 + ringOffset;
  return {
    x: WORLD_ORIGIN_X + Math.cos(angle) * radius,
    y: WORLD_ORIGIN_Y + Math.sin(angle) * radius,
  };
}

// Build the graph from the backend's full transaction graph
// (nodes/edges traced from the blockchain), not just the attribution path.
function buildGraph(result: AnalysisResult, timeframe: Timeframe = DEFAULT_TIMEFRAME): { nodes: GraphNode[]; edges: GraphEdge[] } {
  const backendGraph = result.graph;
  const backendNodes = backendGraph?.nodes ?? [];
  // Pre-compute the set of addresses that lie on the attribution path so we
  // can mark each node/edge with `onPath` for the canvas intro animation +
  // path-focused view.
  const pathAddresses = new Set(
    (result.attribution?.path ?? []).map(a => a.toLowerCase())
  );

  // Timeframe cutoff: filter edges by transaction timestamp. Edges without a
  // timestamp are kept only when the user picks "All" (we can't bucket them
  // safely).
  const cutoff = timeframeCutoff(timeframe);

  if (backendNodes.length > 0) {
    const risk = result.risk_assessment?.risk_score ?? 0;
    const confidence = result.attribution ? Math.round(result.attribution.confidence_score) : undefined;

    // Group raw backend nodes by depth — we'll compute positions per layer
    // so each layer gets its own concentric ring(s) with enough circumference.
    const byDepth = new Map<number, BackendGraphNode[]>();
    for (const node of backendNodes) {
      const d = Math.max(0, node.depth ?? 0);
      if (!byDepth.has(d)) byDepth.set(d, []);
      byDepth.get(d)!.push(node);
    }
    const depthKeys = Array.from(byDepth.keys()).sort((a, b) => a - b);

    const nodes: GraphNode[] = [];
    for (const depth of depthKeys) {
      const layer = byDepth.get(depth)!;
      layer.forEach((node, i) => {
        const isRoot = node.type === 'root';
        const isVasp = node.type === 'vasp' && Boolean(node.vasp_name);
        const type: GraphNodeData['type'] = isRoot ? 'suspect' : isVasp ? 'vasp' : 'intermediary';
        const onPath = node.on_attribution_path === true
          || pathAddresses.has((node.address ?? '').toLowerCase());
        nodes.push({
          id: node.id,
          position: positionInDepth(i, depth),
          data: {
            address: node.address,
            type,
            label: isVasp ? node.vasp_name! : trunc(node.address),
            risk: isRoot ? risk : Math.max(0, risk - depth * 10),
            confidence: isVasp ? confidence : undefined,
            balance: isRoot ? result.wallet_info?.balance : undefined,
            onPath,
          },
        });
      });
    }

    const nodeIds = new Set(nodes.map(n => n.id));
    const edgesRaw = (backendGraph?.edges ?? []).filter(edge =>
      nodeIds.has(edge.source) && nodeIds.has(edge.target)
    );
    const filteredEdges = edgesRaw.filter(edge => {
      if (cutoff.sinceMs == null) return true;
      if (edge.timestamp == null) return cutoff.keepNulls;
      const t = Date.parse(edge.timestamp);
      if (Number.isNaN(t)) return cutoff.keepNulls;
      return t >= cutoff.sinceMs;
    });
    // Prune orphan nodes — anything not connected to a remaining edge after the
    // timeframe cut, except the root wallet (always kept). Without this the
    // graph fills with isolated nodes that visually merge into a black hole.
    const referenced = new Set<string>();
    for (const edge of filteredEdges) { referenced.add(edge.source); referenced.add(edge.target); }
    const rootNodeId = nodes.find(n => n.data.type === 'suspect')?.id;
    const visibleNodes = nodes.filter(n => referenced.has(n.id) || n.id === rootNodeId);
    const visibleIds = new Set(visibleNodes.map(n => n.id));
    const edges: GraphEdge[] = filteredEdges
      .filter(edge => visibleIds.has(edge.source) && visibleIds.has(edge.target))
      .map(edge => ({
        id: edge.id,
        source: edge.source,
        target: edge.target,
        color: edge.on_attribution_path ? '#57c78a' : edge.source === result.wallet_address?.toLowerCase() ? '#f5a524' : '#4e5966',
        onPath: edge.on_attribution_path === true,
      }));

    return { nodes: visibleNodes, edges };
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
  const searchParams = useSearchParams();
  // Initial timeframe comes from the wallet-entry page's selector via
  // ?timeframe=… query param. Falls back to the project's default ('1mo')
  // when the user opened the page directly or the value is invalid.
  const initialTimeframe: Timeframe = (() => {
    const tf = searchParams?.get('timeframe');
    return isTimeframe(tf) ? tf : DEFAULT_TIMEFRAME;
  })();
  const [id, setId] = useState('loading');
  const [selected, setSelected] = useState<GraphNode | null>(null);
  const [layout, setLayout] = useState<GraphLayout>('force');
  const [showLabels, setShowLabels] = useState(true);
  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [phase, setPhase] = useState<'loading' | 'processing' | 'ready' | 'failed'>('loading');
  const [error, setError] = useState('');
  const [rerunning, setRerunning] = useState(false);
  const [timeframe, setTimeframe] = useState<Timeframe>(initialTimeframe);
  const pollRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => { params.then(p => setId(p.id)); }, [params]);

  // Re-sync timeframe if the user navigates with a different ?timeframe=.
  // (Useful for browsers back/forward navigation between analyses.)
  useEffect(() => {
    const tf = searchParams?.get('timeframe');
    if (isTimeframe(tf) && tf !== timeframe) setTimeframe(tf);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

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

  const graph = useMemo(
    () => (result && phase === 'ready' ? buildGraph(result, timeframe) : null),
    [result, phase, timeframe]
  );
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
        <section className="column center-column" style={{ gridColumn: '1 / 3', minWidth: 0, overflow: 'hidden' }}>
          <div className="panel" style={{ height: '100%', minHeight: 0, overflow: 'hidden' }}>
            <div className="panel-header" style={{ flexWrap: 'wrap', gap: 6 }}>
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
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                {phase === 'ready' && (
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
                        onClick={() => setTimeframe(tf.key)}
                        className={`mini-button ${timeframe === tf.key ? 'active' : ''}`}
                        title={tf.key === 'all' ? 'All transactions' : `Last ${tf.label}`}
                        style={{ height: 22, padding: '0 7px', fontSize: 10 }}
                      >
                        {tf.label}
                      </button>
                    ))}
                  </div>
                )}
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
