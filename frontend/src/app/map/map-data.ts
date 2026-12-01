import type { ProviderCoverage } from '@/lib/api';
import { providers, type VASPLocation } from '@/lib/providers';
import { timeframeCutoff, type Timeframe } from '@/lib/timeframe';
import { providerLocation, type ProviderLocation } from './provider-geography';

export type MapView = 'registry' | 'sample' | 'trace';
export type MapLayer = 'risk' | 'volume' | 'density';
export type Measure = 'risk' | 'volume' | 'providers';
export type MapProvider = {
  key: string;
  name: string;
  location?: ProviderLocation;
  aliases?: string[];
  coverage?: { wallets: number; verified: number };
  risk?: VASPLocation['riskLevel'];
  transactions: number;
  volume: number;
  transfers?: TraceTransfer[];
};

export type SavedTrace = {
  status: string;
  chain: string;
  wallet_address: string;
  error?: string;
  timestamp?: string | null;
  completed_at?: string | null;
  attribution?: { vasp_name: string; vasp_address?: string; deposit_address?: string } | null;
  graph?: {
    nodes?: { id: string; address?: string; vasp_name?: string | null }[];
    edges?: { id?: string; tx_hash?: string; timestamp?: string | null; source: string; target: string; asset?: string; value: number; status?: string }[];
  } | null;
};

export type TraceTransfer = { key: string; transaction: string; eth: number };

export const riskLevels = {
  low: { rank: 1, label: 'Low', color: '#63c99a' },
  medium: { rank: 2, label: 'Medium', color: '#f5aa38' },
  high: { rank: 3, label: 'High', color: '#fe7376' },
  critical: { rank: 4, label: 'Critical', color: '#fe7376' },
};

export const sampleProviders: MapProvider[] = providers.map(location => ({
  key: location.id,
  name: location.name,
  location,
  risk: location.riskLevel,
  transactions: location.transactions,
  volume: location.volume,
}));

const legacyNames: Partial<Record<string, string>> = {
  'crypto.com exchange': 'crypto.com',
  'crypto com': 'crypto.com',
  gate: 'gate.io',
  gateio: 'gate.io',
  huobi: 'htx',
  'huobi global': 'htx',
  'mexc global': 'mexc',
  okex: 'okx',
  xt: 'xt.com',
};

export function providerNameKey(name: string) {
  const key = name.trim().toLowerCase();
  return Object.hasOwn(legacyNames, key) ? legacyNames[key] ?? key : key;
}

export function registryProviders(entries: ProviderCoverage[]): MapProvider[] {
  return entries.map(entry => {
    const key = providerNameKey(entry.name);
    const coverage = { wallets: 0, verified: 0 };
    for (const chain of Object.values(entry.chains)) {
      coverage.wallets += chain.wallet_count;
      coverage.verified += chain.verified_count;
    }
    return {
      key,
      name: entry.name,
      aliases: entry.aliases,
      location: providerLocation(key),
      coverage,
      transactions: 0,
      volume: 0,
    };
  });
}

function parseTraceDate(value?: string | null) {
  if (!value) return null;
  const trimmed = value.trim();
  const utc = /([zZ]|[+-]\d{2}:?\d{2}|\bUTC\b)$/.test(trimmed) ? trimmed : trimmed + 'Z';
  const date = Date.parse(utc);
  return Number.isFinite(date) ? date : null;
}

export function traceProviders(trace: SavedTrace, timeframe: Timeframe): MapProvider[] {
  const byAddress = new Map<string, string>();
  const byName = new Map<string, MapProvider>();
  const reference = parseTraceDate(trace.completed_at) ?? parseTraceDate(trace.timestamp);
  if (timeframe !== 'all' && reference === null) return [];
  const cutoff = timeframeCutoff(timeframe, reference ?? 0).sinceMs;

  function register(name: string, ...addresses: (string | undefined)[]) {
    const key = providerNameKey(name);
    if (!key) return;
    if (!byName.has(key)) {
      byName.set(key, { key, name, location: providerLocation(key), transactions: 0, volume: 0, transfers: [] });
    }
    for (const address of addresses) {
      if (address) byAddress.set(address.toLowerCase(), key);
    }
  }

  for (const node of trace.graph?.nodes ?? []) {
    if (node.vasp_name) register(node.vasp_name, node.id, node.address);
  }
  if (trace.attribution) {
    register(trace.attribution.vasp_name, trace.attribution.vasp_address, trace.attribution.deposit_address);
  }

  const edges = new Set<string>();
  for (const edge of trace.graph?.edges ?? []) {
    const date = parseTraceDate(edge.timestamp);
    if (cutoff !== null && (date === null || date < cutoff || (reference !== null && date > reference))) continue;
    const source = byAddress.get(edge.source.toLowerCase());
    const target = byAddress.get(edge.target.toLowerCase());
    if (!source && !target) continue;

    const key = edge.id || [edge.tx_hash, edge.source, edge.target, edge.asset, edge.value].join('|');
    if (edges.has(key)) continue;
    edges.add(key);
    const isEth = edge.asset?.toUpperCase() === 'ETH' || (!edge.asset && trace.chain === 'ethereum');
    const settled = !edge.status || edge.status.toLowerCase() === 'success';
    const transfer = {
      key,
      transaction: edge.tx_hash?.toLowerCase() || key,
      eth: isEth && settled && Number.isFinite(edge.value) && edge.value > 0 ? edge.value : 0,
    };
    for (const provider of new Set([source, target])) {
      if (provider) byName.get(provider)?.transfers?.push(transfer);
    }
  }

  return Array.from(byName.values())
    .filter(provider => timeframe === 'all' || provider.transfers?.length)
    .map(provider => ({ ...provider, ...summarize([provider], false) }));
}

export function summarize(entries: MapProvider[], sample: boolean) {
  if (sample) {
    return {
      transactions: entries.reduce((sum, entry) => sum + entry.transactions, 0),
      volume: entries.reduce((sum, entry) => sum + entry.volume, 0),
    };
  }
  const transactions = new Set<string>();
  const edges = new Map<string, number>();
  for (const entry of entries) {
    for (const transfer of entry.transfers ?? []) {
      transactions.add(transfer.transaction);
      edges.set(transfer.key, transfer.eth);
    }
  }
  return { transactions: transactions.size, volume: Array.from(edges.values()).reduce((sum, eth) => sum + eth, 0) };
}

export function formatVolume(volume: number, sample: boolean) {
  if (sample) return '$' + volume.toLocaleString('en-US', { maximumFractionDigits: 1 }) + 'M';
  if (volume > 0 && volume < 0.0001) return '<0.0001 ETH';
  return volume.toLocaleString('en-US', { maximumFractionDigits: 4 }) + ' ETH';
}

