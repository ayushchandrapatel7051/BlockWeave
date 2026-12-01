'use client';
import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { ArrowLeft, CircleCheck, Globe, Link2, Network, TriangleAlert, RotateCw, Activity, Search } from 'lucide-react';
import type { GraphNode, GraphEdge, GraphLayout, GraphNodeData, PathMeta } from '@/components/graph/GraphCanvas';
import RightPanel from '@/components/panels/RightPanel';
import apiClient, { type CaseRecord } from '@/lib/api';
import dynamic from 'next/dynamic';
import CreateCaseModal from '@/components/cases/CreateCaseModal';
import { DEFAULT_TIMEFRAME, TIMEFRAMES, isTimeframe, timeframeCutoff, type Timeframe } from '@/lib/timeframe';
import { formatVaspEntity } from '@/lib/entityLabels';
import { mapHref } from '@/lib/providers';
import { WatchWalletButton } from '@/components/watchlist/WatchWalletButton';
import AnalysisTransferList, { type TraceTransfer } from './AnalysisTransferList';

const GraphCanvas = dynamic(() => import('@/components/graph/GraphCanvas'), {
  ssr: false,
  loading: () => <div className="empty-state">Loading network renderer...</div>,
});

interface BackendGraphNode {
  id: string;
  address?: string;
  type: 'root' | 'wallet' | 'contract' | 'vasp' | 'mixer' | 'sanctioned' | string;
  depth: number;
  vasp_name?: string | null;
  vasp_type?: string | null;
  entity_name?: string | null;
  sanction_type?: string | null;
  is_sanctioned?: boolean;
  is_mixer?: boolean;
  risk_score?: number | null;
  balance?: number | null;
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
  timestamp?: string | null;
  completed_at?: string | null;
  wallet_info?: { address?: string; balance?: number; tx_count?: number; first_seen?: string; last_active?: string };
  graph?: AnalysisGraph | null;
  attribution?: {
    vasp_name: string; vasp_type: string; confidence_score: number;
    confidence_level: string; hops: number; path: string[];
    vasp_address?: string; deposit_address: string; direction?: string;
    total_value_traced: number;
  } | null;
  risk_assessment?: {
    risk_score: number; risk_level: string;
    risk_factors?: Array<{ type?: string; score?: number; severity?: string; description?: string }>;
    ml_anomaly_score?: number | null;
    supervised_risk_probability?: number | null;
    supervised_model_available?: boolean;
    supervised_probability_reliable?: boolean;
    ml_in_training_set?: boolean;
    known_risk_match?: boolean;
    known_risk_evidence?: {
      matched?: boolean;
      entity_name?: string | null;
      sanction_type?: string | null;
      description?: string | null;
      source?: string | null;
      listed_date?: string | null;
    } | null;
    evidence_quality?: string | null;
    data_completeness?: number | null;
    behavioral_findings?: string[];
    behavioral_attributions?: Array<{
      feature: string; value?: number; contribution: number;
      direction?: 'increases_risk' | 'decreases_risk';
    }>;
    graph_features?: {
      in_degree?: number | null;
      out_degree?: number | null;
      risky_neighbor_count?: number | null;
      vasp_neighbor_count?: number | null;
      min_hop_to_risky_address?: number | null;
      two_hop_unique_addresses?: number | null;
    } | null;
    score_breakdown?: Record<string, unknown>;
  } | null;
}

const TRACE_STAGES = ['Validating address', 'Fetching transaction history', 'Tracing transaction paths', 'Identifying VASPs', 'Calculating confidence', 'Assessing risk'];
const trunc = (addr: string) => (addr.length > 12 ? `${addr.slice(0, 6)}...${addr.slice(-4)}` : addr);
const traceDateFormat = new Intl.DateTimeFormat('en-GB', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'UTC',
});
const parseUtcMs = (ts?: string | null): number => {
  if (!ts) return Number.NaN;
  const trimmed = ts.trim();
  const hasZone = /([zZ]|[+-]\d{2}:?\d{2}|\bUTC\b)$/.test(trimmed);
  return Date.parse(hasZone ? trimmed : `${trimmed}Z`);
};

// World-space constants — also used by GraphCanvas to position the camera.
// Origin is the centre of the whole layout. y grows downward to match the
// canvas texture coordinates used by the existing force layout in GraphCanvas.
const WORLD_ORIGIN_X = 300;
const WORLD_ORIGIN_Y = 220;

// Horizontal layered layout: the suspect sits on the left and every BFS depth
// forms a vertical column to its right, so money flow reads left → right
// instead of collapsing into one dense centered blob. Values are in the pixel
// space GraphCanvas' forcePosition divides by 55.
const COLUMN_GAP_PX = 180;  // horizontal distance between depth columns
const ROW_GAP_PX = 64;      // vertical distance between nodes inside a column
const MAX_COLUMN_PX = 760;  // column height budget before wrapping
const SUB_GAP_PX = 110;     // horizontal distance between wrapped sub-columns
const NODES_PER_COLUMN = Math.max(1, Math.floor(MAX_COLUMN_PX / ROW_GAP_PX));

// Slot of the index-th node inside its depth layer. Layers taller than
// MAX_COLUMN_PX wrap into extra sub-columns placed to the right.
function positionInLayer(index: number, layerCount: number): { row: number; subColumn: number; subColumnCount: number } {
  const subColumn = Math.floor(index / NODES_PER_COLUMN);
  const row = index - subColumn * NODES_PER_COLUMN;
  const subColumnCount = Math.max(1, Math.min(NODES_PER_COLUMN, layerCount - subColumn * NODES_PER_COLUMN));
  return { row, subColumn, subColumnCount };
}

interface BuiltGraph {
  nodes: GraphNode[];
  edges: GraphEdge[];
  transfers: TraceTransfer[];
  inWindowEdgeCount: number;
  inWindowNodeCount: number;
  attributionOutsideWindow: boolean;
  attributionDate: string | null;
  attributionIsFirstIncoming: boolean;
}

// Build the graph from the backend's full transaction graph
// (nodes/edges traced from the blockchain), not just the attribution path.
function buildGraph(result: AnalysisResult, timeframe: Timeframe = DEFAULT_TIMEFRAME): BuiltGraph {
  const backendGraph = result.graph;
  const backendNodes = backendGraph?.nodes ?? [];
  // Pre-compute the set of addresses that lie on the attribution path so we
  // can mark each node/edge with `onPath` for the canvas intro animation +
  // path-focused view.
  const pathAddresses = new Set(
    (result.attribution?.path ?? []).map(a => a.toLowerCase())
  );

  // Anchor the window to the stored trace so shared links keep the same transfers.
  const traceMs = parseUtcMs(result.completed_at ?? result.timestamp);
  const cutoff = timeframeCutoff(timeframe, Number.isFinite(traceMs) ? traceMs : undefined);

  if (backendNodes.length > 0) {
    const risk = result.risk_assessment?.risk_score ?? 0;
    const confidence = result.attribution ? Math.round(result.attribution.confidence_score) : undefined;
    const rootAddress = result.wallet_address.toLowerCase();
    const rootNodeId = backendNodes.find(n => n.type === 'root')?.id
      ?? backendNodes.find(n => n.id === backendGraph?.root || (n.address ?? n.id).toLowerCase() === rootAddress)?.id;

    // Filter edges (endpoints + timeframe) first, then prune every node left
    // without an edge (root always stays). Positions are computed only for
    // surviving nodes so columns stay centred after pruning.
    const backendIds = new Set(backendNodes.map(n => n.id));
    const withinTimeframe = (edge: BackendGraphEdge) => {
      if (cutoff.sinceMs == null) return true;
      if (edge.timestamp == null) return cutoff.keepNulls;
      const t = parseUtcMs(edge.timestamp);
      if (Number.isNaN(t)) return cutoff.keepNulls;
      return t >= cutoff.sinceMs;
    };
    const filteredEdges = (backendGraph?.edges ?? []).filter(edge =>
      backendIds.has(edge.source)
      && backendIds.has(edge.target)
      && (edge.on_attribution_path === true || withinTimeframe(edge))
    );
    const inWindowEdges = filteredEdges.filter(withinTimeframe);
    const inWindowNodeIds = new Set<string>();
    if (rootNodeId) inWindowNodeIds.add(rootNodeId);
    for (const edge of inWindowEdges) {
      inWindowNodeIds.add(edge.source);
      inWindowNodeIds.add(edge.target);
    }
    const attrEdges = filteredEdges.filter(e => e.on_attribution_path === true);
    const attributionOutsideWindow = attrEdges.length > 0 && attrEdges.every(e => !withinTimeframe(e));
    let attributionDate: string | null = null;
    let attrIncomingMs: number | null = null;
    if (attrEdges.length > 0) {
      const ts = attrEdges.map(e => e.timestamp).find((t): t is string => Boolean(t));
      if (ts) {
        const parsed = parseUtcMs(ts);
        if (!Number.isNaN(parsed)) {
          attributionDate = new Date(parsed).toISOString().slice(0, 10);
          attrIncomingMs = parsed;
        }
      }
    }
    // Item 12: Verify from actual full-history incoming timestamps whether the
    // attribution tx is genuinely the target's first incoming tx before saying "first funding".
    const rootAddrLower = (result.wallet_address ?? '').toLowerCase();
    let minIncomingMs: number | null = null;
    for (const edge of backendGraph?.edges ?? []) {
      if ((edge.target ?? '').toLowerCase() !== rootAddrLower || !edge.timestamp) continue;
      const ms = parseUtcMs(edge.timestamp);
      if (!Number.isNaN(ms) && (minIncomingMs === null || ms < minIncomingMs)) {
        minIncomingMs = ms;
      }
    }
    let firstSeenMs: number | null = null;
    if (result.wallet_info?.first_seen) {
      const fs = parseUtcMs(result.wallet_info.first_seen);
      if (!Number.isNaN(fs)) firstSeenMs = fs;
    }
    const attributionIsFirstIncoming = Boolean(
      attrIncomingMs !== null
      && minIncomingMs !== null
      && attrIncomingMs <= minIncomingMs
      && (firstSeenMs === null || attrIncomingMs <= firstSeenMs)
      && attrEdges.some(e => (e.target ?? '').toLowerCase() === rootAddrLower)
    );
    const referenced = new Set<string>();
    for (const edge of filteredEdges) { referenced.add(edge.source); referenced.add(edge.target); }
    const visibleBackend = backendNodes.filter(n => referenced.has(n.id) || n.id === rootNodeId);

    // Group surviving nodes by depth — each depth forms its own vertical
    // column (plus wrapped sub-columns when a layer is too tall).
    const byDepth = new Map<number, BackendGraphNode[]>();
    for (const node of visibleBackend) {
      const d = Math.max(0, node.depth ?? 0);
      if (!byDepth.has(d)) byDepth.set(d, []);
      byDepth.get(d)!.push(node);
    }
    const depthKeys = Array.from(byDepth.keys()).sort((a, b) => a - b);

    // Horizontal placement per depth: each depth column starts COLUMN_GAP_PX
    // right of the previous depth's last sub-column, and the whole span is
    // centred on the origin so the camera fit doesn't waste half the view.
    const columnBaseX = new Map<number, number>();
    let totalWidth = 0;
    for (const depth of depthKeys) {
      const subColumns = Math.max(1, Math.ceil(byDepth.get(depth)!.length / NODES_PER_COLUMN));
      columnBaseX.set(depth, totalWidth);
      totalWidth += (subColumns - 1) * SUB_GAP_PX + COLUMN_GAP_PX;
    }
    totalWidth -= COLUMN_GAP_PX;

    const nodes: GraphNode[] = [];
    for (const depth of depthKeys) {
      const layer = byDepth.get(depth)!;
      layer.forEach((node, i) => {
        const address = node.address ?? node.id;
        const isRoot = node.id === rootNodeId;
        const isMixer = node.type === 'mixer' || node.is_mixer === true;
        const isSanctioned = node.type === 'sanctioned' || node.is_sanctioned === true;
        const isVasp = node.type === 'vasp' && Boolean(node.vasp_name);
        const type: GraphNodeData['type'] = isRoot
          ? 'suspect'
          : isMixer
            ? 'mixer'
            : isSanctioned
              ? 'sanctioned'
              : isVasp
                ? 'vasp'
                : 'intermediary';
        const onPath = node.on_attribution_path === true
          || pathAddresses.has(address.toLowerCase());
        const { row, subColumn, subColumnCount } = positionInLayer(i, layer.length);
        const nodeRisk = isRoot
          ? risk
          : (typeof node.risk_score === 'number' ? node.risk_score : undefined);
        const entityName = node.entity_name
          || (isRoot ? result.risk_assessment?.known_risk_evidence?.entity_name ?? undefined : undefined)
          || (isVasp ? node.vasp_name ?? undefined : undefined);
        nodes.push({
          id: node.id,
          position: {
            x: WORLD_ORIGIN_X + columnBaseX.get(depth)! + subColumn * SUB_GAP_PX - totalWidth / 2,
            y: WORLD_ORIGIN_Y + (row - (subColumnCount - 1) / 2) * ROW_GAP_PX,
          },
          data: {
            address,
            type,
            label: entityName || trunc(address),
            entityName,
            sanctionType: node.sanction_type
              || (isRoot ? result.risk_assessment?.known_risk_evidence?.sanction_type ?? undefined : undefined),
            isSanctioned: isSanctioned || (isRoot && Boolean(result.risk_assessment?.known_risk_match)),
            risk: nodeRisk,
            confidence: isVasp ? confidence : undefined,
            vaspType: isVasp ? (node.vasp_type ?? result.attribution?.vasp_type ?? undefined) : undefined,
            balance: isRoot
              ? result.wallet_info?.balance
              : (typeof node.balance === 'number' ? node.balance : undefined),
            onPath,
          },
        });
      });
    }

    // Aggregate edges by directed (source, target) pair so multi-tx pairs render
    // as a single value-scaled edge instead of stacked duplicates.
    const rootLower = (result.wallet_address ?? '').toLowerCase();
    const defaultAsset = result.chain === 'bitcoin' ? 'BTC' : 'ETH';
    const nodeFlowTotals = new Map<string, number>();
    interface AggEdge {
      source: string;
      target: string;
      txCount: number;
      inWindowTxCount: number;
      totalValue: number;
      asset: string;
      onPath: boolean;
      allOutsideWindow: boolean;
    }
    const edgeGroups = new Map<string, AggEdge>();
    for (const edge of filteredEdges) {
      const key = `${edge.source}->${edge.target}`;
      const inWin = withinTimeframe(edge);
      const val = typeof edge.value === 'number' && Number.isFinite(edge.value) ? edge.value : 0;
      nodeFlowTotals.set(edge.source, (nodeFlowTotals.get(edge.source) ?? 0) + val);
      nodeFlowTotals.set(edge.target, (nodeFlowTotals.get(edge.target) ?? 0) + val);
      const existing = edgeGroups.get(key);
      if (existing) {
        existing.txCount += 1;
        if (inWin) existing.inWindowTxCount += 1;
        existing.totalValue += val;
        if (edge.on_attribution_path === true) existing.onPath = true;
        if (inWin) existing.allOutsideWindow = false;
      } else {
        edgeGroups.set(key, {
          source: edge.source,
          target: edge.target,
          txCount: 1,
          inWindowTxCount: inWin ? 1 : 0,
          totalValue: val,
          asset: edge.asset || defaultAsset,
          onPath: edge.on_attribution_path === true,
          allOutsideWindow: !inWin,
        });
      }
    }

    // Stamp totalFlow onto each node so GraphCanvas can size/sort wallets by volume
    for (const n of nodes) {
      n.data.totalFlow = Number((nodeFlowTotals.get(n.id) ?? 0).toFixed(6));
    }

    const edges: GraphEdge[] = Array.from(edgeGroups.values()).map(g => {
      const direction: GraphEdge['direction'] = g.source === rootLower
        ? 'outgoing'
        : g.target === rootLower
          ? 'incoming'
          : 'peer';
      const hasReverse = edgeGroups.has(`${g.target}->${g.source}`);
      const color = g.onPath
        ? '#22d38a'
        : direction === 'outgoing'
          ? '#f5a524'
          : direction === 'incoming'
            ? '#5b8def'
            : '#64748b';
      return {
        id: `${g.source}->${g.target}`,
        source: g.source,
        target: g.target,
        color,
        onPath: g.onPath,
        outsideWindow: g.allOutsideWindow,
        txCount: g.txCount,
        totalValue: Number(g.totalValue.toFixed(6)),
        asset: g.asset,
        direction,
        hasReverse,
      };
    });

    return {
      nodes,
      edges,
      transfers: filteredEdges.filter(edge => edge.tx_hash).map(edge => ({
        ...edge,
        timestampMs: parseUtcMs(edge.timestamp),
        outsideWindow: !withinTimeframe(edge),
      })),
      inWindowEdgeCount: inWindowEdges.length,
      inWindowNodeCount: inWindowNodeIds.size,
      attributionOutsideWindow,
      attributionDate,
      attributionIsFirstIncoming,
    };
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

  return {
    nodes,
    edges,
    transfers: [],
    inWindowEdgeCount: edges.length,
    inWindowNodeCount: nodes.length,
    attributionOutsideWindow: false,
    attributionDate: null,
    attributionIsFirstIncoming: false,
  };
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

function EntityPicker({ nodes, selectEntity }: { nodes: GraphNode[]; selectEntity: (node: GraphNode) => void }) {
  const [query, setQuery] = useState('');
  const term = query.trim().toLowerCase();
  const matching = useMemo(() => term ? nodes.filter(node => (
    node.data.address?.toLowerCase().includes(term) || node.data.label?.toLowerCase().includes(term)
  )) : [], [nodes, term]);

  return (
    <div className="mb-3">
      <div className="workspace-search">
        <Search size={14} aria-hidden="true" />
        <input className="themed-input" type="search" aria-label="Find a graph entity" placeholder="Find an entity by name or address…" value={query} onChange={event => setQuery(event.target.value)} />
      </div>
      {term && (matching.length ? (
        <ul className="explorer-list mt-2">
          {matching.slice(0, 6).map(node => (
            <li key={node.id}>
              <button className="explorer-row" type="button" onClick={() => { selectEntity(node); setQuery(''); }}>
                <span className="min-w-0">
                  <strong className="block truncate">{node.data.label ?? trunc(node.id)}</strong>
                  <small title={node.data.address}>{trunc(node.data.address ?? node.id)}</small>
                </span>
              </button>
            </li>
          ))}
          {matching.length > 6 && <li className="p-2 text-xs text-ink-2">Refine the search to see more specific matches.</li>}
        </ul>
      ) : <p className="p-2 text-xs text-ink-2">No matching entities in this graph view.</p>)}
    </div>
  );
}

export default function AnalysisWorkspace({ id, caseRecord, graphMode = false }: {
  id: string;
  caseRecord?: CaseRecord;
  graphMode?: boolean;
}) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const candidate = searchParams.get('timeframe');
  const timeframe = isTimeframe(candidate) ? candidate
    : isTimeframe(caseRecord?.timeframe) ? caseRecord.timeframe : DEFAULT_TIMEFRAME;
  const selectedId = searchParams.get('entity');
  const contextualCaseId = caseRecord?.id ?? searchParams.get('case');

  const updateView = useCallback((name: 'timeframe' | 'entity' | 'hub', value: string | null) => {
    const url = new URL(window.location.href);
    if (value === null) url.searchParams.delete(name);
    else url.searchParams.set(name, value);
    window.history.replaceState(null, '', url);
  }, []);

  const selectEntity = useCallback((node: GraphNode | null) => {
    updateView('entity', node?.id ?? null);
  }, [updateView]);

  const [layout, setLayout] = useState<GraphLayout>('radial');
  const hubFilter = searchParams.get('hub') === 'all' ? 'all' : 'key';
  const [showLabels, setShowLabels] = useState(true);
  const [pathViewState, setPathViewState] = useState<{ active: boolean; visibleCount: number }>({
    active: false,
    visibleCount: 0,
  });
  const handlePathModeChange = useCallback((active: boolean, visibleCount: number) => {
    setPathViewState(prev =>
      prev.active === active && prev.visibleCount === visibleCount
        ? prev
        : { active, visibleCount }
    );
  }, []);
  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [phase, setPhase] = useState<'loading' | 'processing' | 'ready' | 'failed'>('loading');
  const [error, setError] = useState('');
  const [rerunning, setRerunning] = useState(false);
  const [shareStatus, setShareStatus] = useState('');

  // Case-creation state. The modal opens when the user clicks "Create Case"
  // next to the wallet address. Once the backend confirms, we briefly
  // surface a success toast with a link into the case so the user can jump
  // straight to it.
  const [createCaseOpen, setCreateCaseOpen] = useState(false);
  const [savedCase, setSavedCase] = useState<CaseRecord | null>(null);
  const [savedCaseNotice, setSavedCaseNotice] = useState<string | null>(null);
  const caseId = contextualCaseId ?? savedCase?.id;
  const backHref = caseId ? `/cases/${encodeURIComponent(caseId)}` : graphMode ? '/graph' : '/';
  const backLabel = caseId ? 'Back to case' : graphMode ? 'Back to Graph' : 'Back to overview';

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function poll() {
      try {
        const data: AnalysisResult = await apiClient.getAnalysisResult(id);
        if (!active) return;
        setError('');
        setResult(data);
        if (data.status === 'processing') {
          setPhase('processing');
          timer = setTimeout(poll, 2500);
        } else if (data.status === 'failed') {
          setError(data.error || 'Analysis failed');
          setPhase('failed');
        } else {
          setPhase('ready');
        }
      } catch (err) {
        if (!active) return;
        const status = (err as { response?: { status?: number } }).response?.status;
        if (status === 404 || status === 400) {
          setError('Analysis not found. Run a new wallet analysis from Graph.');
          setPhase('failed');
        } else {
          setError('Waiting to reconnect to the analysis service…');
          timer = setTimeout(poll, 5000);
        }
      }
    }

    void poll();
    return () => { active = false; clearTimeout(timer); };
  }, [id]);

  useEffect(() => {
    if (!shareStatus) return;
    const timer = setTimeout(() => setShareStatus(''), 4500);
    return () => clearTimeout(timer);
  }, [shareStatus]);

  useEffect(() => {
    if (!savedCaseNotice) return;
    const timer = setTimeout(() => setSavedCaseNotice(null), 6000);
    return () => clearTimeout(timer);
  }, [savedCaseNotice]);

  const rerun = async () => {
    if (!result?.wallet_address || rerunning) return;
    setRerunning(true);
    try {
      const submitted = await apiClient.analyzeWallet({ wallet_address: result.wallet_address, chain: result.chain });
      if (!submitted?.analysis_id) throw new Error('Missing analysis ID');
      const query = new URLSearchParams({ timeframe });
      if (graphMode) query.set('analysis', submitted.analysis_id);
      router.push(graphMode ? `/graph?${query}` : `/analysis/${encodeURIComponent(submitted.analysis_id)}?${query}`);
    } catch {
      setError('Could not restart the analysis. Try again when the analysis service is available.');
      setRerunning(false);
    }
  };

  async function copyGraphLink() {
    const query = new URLSearchParams({ timeframe });
    if (caseId) query.set('case', caseId);
    else query.set('analysis', id);
    if (selectedId) query.set('entity', selectedId);
    if (hubFilter === 'all') query.set('hub', 'all');
    try {
      await navigator.clipboard.writeText(new URL(`/graph?${query}`, window.location.origin).href);
      setShareStatus('Graph link copied');
    } catch {
      setShareStatus('Copy the link from the address bar.');
    }
  }

  const graph = useMemo(
    () => (result && phase === 'ready' ? buildGraph(result, timeframe) : null),
    [result, phase, timeframe]
  );

  // B7: Hub view filter — when nodes > 100, default to Key entities
  // (target + all threats + all VASPs + top 25 flows by value).
  const isHub = Boolean(graph && graph.nodes.length > 100);
  const selected = graph?.nodes.find(node => node.id === selectedId) ?? null;
  const displayGraph = useMemo(() => {
    if (!graph) return null;
    if (!isHub || hubFilter === 'all') {
      return {
        nodes: graph.nodes,
        edges: graph.edges,
        shownCount: graph.inWindowNodeCount,
        totalCount: graph.inWindowNodeCount,
        filtered: false,
      };
    }

    const keepIds = new Set<string>();
    for (const n of graph.nodes) {
      const t = n.data?.type;
      if (t === 'suspect' || t === 'sanctioned' || t === 'mixer' || t === 'vasp' || n.data?.onPath) {
        keepIds.add(n.id);
      }
    }
    // Add the top 25 normal-wallet flows by total volume (distinct from already-included key entities)
    const topNormalWallets = graph.nodes
      .filter(n => !keepIds.has(n.id))
      .sort((a, b) => (b.data?.totalFlow ?? 0) - (a.data?.totalFlow ?? 0))
      .slice(0, 25);
    for (const n of topNormalWallets) {
      keepIds.add(n.id);
    }

    const filteredNodes = graph.nodes.filter(n => keepIds.has(n.id));
    const filteredEdges = graph.edges.filter(e => keepIds.has(e.source) && keepIds.has(e.target));
    return {
      nodes: filteredNodes,
      edges: filteredEdges,
      shownCount: filteredNodes.length,
      totalCount: graph.nodes.length,
      filtered: true,
    };
  }, [graph, isHub, hubFilter]);

  const pathMeta: PathMeta | null = useMemo(() => {
    if (!result?.attribution || !graph) return null;
    const tfLabel = TIMEFRAMES.find(t => t.key === timeframe)?.label ?? timeframe;
    const rawDir = result.attribution.direction === 'incoming' ? 'incoming' : 'outgoing';
    return {
      pathOrder: result.attribution.path ?? [],
      vaspName: result.attribution.vasp_name,
      vaspType: result.attribution.vasp_type,
      vaspAddress: result.attribution.vasp_address || result.attribution.deposit_address,
      direction: rawDir,
      hops: result.attribution.hops,
      totalValue: result.attribution.total_value_traced,
      asset: result.chain === 'bitcoin' ? 'BTC' : 'ETH',
      date: graph.attributionDate,
      outsideWindow: graph.attributionOutsideWindow,
      timeframeLabel: tfLabel,
      isFirstIncoming: graph.attributionIsFirstIncoming,
    };
  }, [result, graph, timeframe]);

  const vaspName = phase === 'ready' ? result?.attribution?.vasp_name : undefined;
  const vaspEntity = phase === 'ready' && result?.attribution
    ? formatVaspEntity({
        vaspName: result.attribution.vasp_name,
        vaspType: result.attribution.vasp_type,
        address: result.attribution.vasp_address || result.attribution.deposit_address,
      })
    : null;
  const displayWallet = result?.wallet_address ?? caseRecord?.wallet_address ?? searchParams.get('wallet') ?? id;
  const traceDate = parseUtcMs(result?.completed_at ?? result?.timestamp);

  return (
    <>
      <main className="workspace-page visual-workspace analysis-workspace">
        <section className="visual-canvas" aria-labelledby="wallet-network-title">
          <div className="flex h-full min-h-0 flex-col">
            <div className="panel-header analysis-toolbar">
              <div className="panel-title analysis-title">
                <Link href={backHref} className="mini-button" aria-label={backLabel} title={backLabel} style={{ padding: '0 6px', height: 22, display: 'inline-flex', alignItems: 'center', marginRight: 4 }}>
                  <ArrowLeft size={12}/>
                </Link>
                <i className="tick" aria-hidden="true">◆</i> <h1 id="wallet-network-title">Wallet network</h1>
                <span className="mono" style={{ color: 'var(--ink-3)', textTransform: 'none', letterSpacing: 0 }}>
                  {result?.wallet_address || caseRecord?.wallet_address ? trunc(displayWallet) : '—'}
                </span>
                {(caseRecord ?? savedCase) && <span className="chain mono">{(caseRecord ?? savedCase)?.case_number}</span>}
                {phase === 'ready' && <span className="chain mono">{result?.chain ?? 'Ethereum'}</span>}
                {phase === 'ready' && graph && displayGraph && (
                  <span className="mono" data-testid="header-node-count" style={{ color: 'var(--ink-3)', textTransform: 'none', letterSpacing: 0 }}>
                    {pathViewState.active
                      ? `· Path: ${pathViewState.visibleCount} of ${displayGraph.totalCount} nodes`
                      : displayGraph.filtered
                        ? `· ${displayGraph.shownCount} of ${displayGraph.totalCount} nodes shown`
                        : `· ${graph.inWindowNodeCount} nodes · ${graph.inWindowEdgeCount} txs`}
                  </span>
                )}
                {vaspName && vaspEntity && (
                  <span className="mono" style={{ color: graph?.attributionOutsideWindow ? 'var(--warn)' : 'var(--good)', textTransform: 'none', letterSpacing: 0 }}>
                    {result!.attribution!.direction === 'incoming' ? '←' : '→'} {vaspEntity.title} · {result!.attribution!.hops} hop{result!.attribution!.hops === 1 ? '' : 's'} · {Math.round(result!.attribution!.confidence_score)}%
                    {graph?.attributionOutsideWindow ? ` (outside ${TIMEFRAMES.find(t => t.key === timeframe)?.label ?? timeframe} window)` : ''}
                  </span>
                )}
              </div>

              <div className="workspace-actions">
                {phase === 'ready' && isHub && (
                  <div
                    role="group"
                    aria-label="Node visibility filter"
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
                    <button
                      type="button"
                      data-testid="btn-key-entities"
                      onClick={() => updateView('hub', null)}
                      className={`mini-button ${hubFilter === 'key' ? 'active' : ''}`}
                      style={{ height: 22, padding: '0 8px', fontSize: 10 }}
                      title="Show target, threats, VASPs, and top 25 flows"
                    >
                      Key entities
                    </button>
                    <button
                      type="button"
                      data-testid="btn-all-entities"
                      onClick={() => updateView('hub', 'all')}
                      className={`mini-button ${hubFilter === 'all' ? 'active' : ''}`}
                      style={{ height: 22, padding: '0 8px', fontSize: 10 }}
                      title="Show all traced nodes"
                    >
                      All
                    </button>
                  </div>
                )}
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
                        data-testid={`tf-${tf.key}`}
                        onClick={() => updateView('timeframe', tf.key)}
                        aria-pressed={timeframe === tf.key}
                        className={`mini-button ${timeframe === tf.key ? 'active' : ''}`}
                        title={tf.key === 'all' ? 'All transactions in this trace' : `${tf.label} leading up to this trace`}
                        style={{ height: 22, padding: '0 7px', fontSize: 10 }}
                      >
                        {tf.label}
                      </button>
                    ))}
                  </div>
                )}
                <button data-testid="btn-force" className={`mini-button ${layout === 'force' ? 'active' : ''}`} onClick={() => setLayout('force')}>Force</button>
                <button data-testid="btn-radial" className={`mini-button ${layout === 'radial' ? 'active' : ''}`} onClick={() => setLayout('radial')}>Radial</button>
                <button data-testid="btn-labels" className={`mini-button ${showLabels ? 'active' : ''}`} onClick={() => setShowLabels(value => !value)}>Labels</button>
                {phase === 'ready' && <Link className="mini-button" href={caseRecord ? mapHref('case', caseRecord.id, timeframe) : mapHref('analysis', id, timeframe)}><Globe size={12} aria-hidden="true" /> Provider map</Link>}
                {phase === 'ready' && <button className="mini-button" onClick={copyGraphLink}><Link2 size={12} /> Copy graph link</button>}
              </div>
            </div>
            <div style={{ flex: 1, minHeight: 0, position: 'relative' }}>
              {(phase === 'loading' || phase === 'processing') && <>
                <TracingView wallet={displayWallet} chain={result?.chain ?? caseRecord?.chain ?? 'ethereum'}/>
                {error && <div className="absolute bottom-3 left-3 rounded bg-bg-1 px-3 py-2 text-sm text-ink-1" role="status">{error}</div>}
              </>}
              {shareStatus && <div className="absolute bottom-3 right-3 z-20 rounded border border-line-strong bg-bg-1 px-3 py-2 text-sm text-ink-0 shadow-lg" role="status">{shareStatus}</div>}
              {phase === 'failed' && (
                <div className="empty-state">
                  <TriangleAlert size={30} color="var(--crit)"/>
                  <div>
                    <strong style={{ display: 'block', marginBottom: 6, maxWidth: 460 }}>{error}</strong>
                    <div style={{ display: 'flex', gap: 8, justifyContent: 'center', marginTop: 8 }}>
                      <button className="btn-primary" onClick={rerun} disabled={rerunning || !result?.wallet_address}><RotateCw size={12}/> Re-run analysis</button>
                      <Link href={backHref} className="btn-secondary">{backLabel}</Link>
                    </div>
                  </div>
                </div>
              )}
              {phase === 'ready' && graph && displayGraph && (
                displayGraph.nodes.length > 0
                  ? <GraphCanvas nodes={displayGraph.nodes} edges={displayGraph.edges} layout={layout} showLabels={showLabels} pathMeta={pathMeta} onNodeClick={selectEntity} selectedNodeId={selectedId} onPathModeChange={handlePathModeChange}/>
                  : <div className="empty-state"><Network size={30} color="var(--ink-3)"/><span>No graph data available for this analysis.</span></div>
              )}
            </div>
          </div>
        </section>
        <aside className="visual-sidebar" aria-label="Investigation details">
          <RightPanel
            selectedNode={selected}
            analysis={phase === 'ready' ? result : null}
            phase={phase}
            vaspFound={Boolean(vaspName)}
            onCreateCase={caseId ? undefined : () => setCreateCaseOpen(true)}
            caseSaved={Boolean(caseId)}
            entityPicker={displayGraph?.nodes.length ? <EntityPicker nodes={displayGraph.nodes} selectEntity={selectEntity} /> : null}
            overviewActions={phase === 'ready' && result?.wallet_address && (
              <div className="mb-4 grid gap-3">
                <dl className="grid gap-2 rounded border border-line bg-bg-2 p-3 text-xs">
                  <div className="flex flex-wrap justify-between gap-x-2">
                    <dt className="text-ink-2">Data source</dt><dd className="text-ink-1">Saved {result.chain === 'bitcoin' ? 'Bitcoin' : 'Ethereum'} wallet trace</dd>
                  </div>
                  <div className="flex flex-wrap justify-between gap-x-2">
                    <dt className="text-ink-2">{result.completed_at ? 'Trace completed' : 'Trace started'}</dt>
                    <dd className="mono text-ink-1">{Number.isFinite(traceDate) ? `${traceDateFormat.format(traceDate)} UTC` : 'Unavailable'}</dd>
                  </div>
                </dl>
                <div className="flex flex-wrap gap-2">
                  <WatchWalletButton address={selected?.data.address ?? result.wallet_address} chain={result.chain} analysisId={!selected || selected.data.address?.toLowerCase() === result.wallet_address.toLowerCase() ? id : undefined} />
                  {caseId && <Link className="btn-secondary" href={backHref}>Open case workspace</Link>}
                </div>
              </div>
            )}
            transfers={phase === 'ready' && result && graph ? (
              <AnalysisTransferList
                key={`${timeframe}:${selectedId ?? ''}`}
                transfers={graph.transfers}
                selectedId={selected?.id ?? null}
                chain={result.chain}
                caseId={caseId ?? undefined}
                onCreateCase={() => setCreateCaseOpen(true)}
              />
            ) : null}
            attributionOutsideWindow={Boolean(graph?.attributionOutsideWindow)}
            attributionDate={graph?.attributionDate ?? null}
            timeframeLabel={TIMEFRAMES.find(t => t.key === timeframe)?.label ?? timeframe}
          />
        </aside>
      </main>

      <CreateCaseModal
        open={createCaseOpen}
        analysisId={phase === 'ready' ? id : null}
        walletAddress={result?.wallet_address ?? null}
        timeframe={timeframe}
        onClose={() => setCreateCaseOpen(false)}
        onCreated={(caseRecord, alreadyExists) => {
          setSavedCase(caseRecord);
          setCreateCaseOpen(false);
          setSavedCaseNotice(
            alreadyExists
              ? `This analysis is already linked to case ${caseRecord.case_number}.`
              : `Case ${caseRecord.case_number} saved.`
          );
        }}
      />

      {savedCaseNotice && savedCase && (
        <Link
          href={`/cases/${encodeURIComponent(savedCase.id)}`}
          style={{
            position: 'fixed',
            right: 24,
            bottom: 36,
            zIndex: 55,
            display: 'inline-flex',
            alignItems: 'center',
            gap: 8,
            padding: '10px 14px',
            background: 'rgba(34, 211, 138, .12)',
            border: '1px solid rgba(34, 211, 138, .45)',
            borderRadius: 6,
            color: 'var(--good)',
            fontSize: 12,
            fontWeight: 600,
            cursor: 'pointer',
            boxShadow: '0 10px 30px rgba(0,0,0,.45)',
          }}
          title="Open case workspace"
        >
          <CircleCheck size={14} />
          <span role="status">{savedCaseNotice}</span>
          <span style={{ marginLeft: 4, color: 'var(--ink-0)', textDecoration: 'underline' }}>
            View
          </span>
        </Link>
      )}
    </>
  );
}
