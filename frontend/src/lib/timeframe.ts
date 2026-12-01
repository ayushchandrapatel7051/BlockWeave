// Shared timeframe options used by the wallet entry page and the analysis
// graph. Centralised here so the entry-page selector and the analysis page
// stay in lockstep, and so we can pass the timeframe as a URL query param
// without serialising arbitrary objects.

export type Timeframe = '15d' | '1mo' | '1yr' | '2yr' | 'all';

export const TIMEFRAMES: ReadonlyArray<{ key: Timeframe; label: string; days: number | null }> = [
  { key: '15d', label: '15d', days: 15 },
  { key: '1mo', label: '1mo', days: 30 },
  { key: '1yr', label: '1yr', days: 365 },
  { key: '2yr', label: '2yr', days: 730 },
  { key: 'all', label: 'All', days: null },
];

export const DEFAULT_TIMEFRAME: Timeframe = '1mo';

export const TIMEFRAME_KEYS = new Set<Timeframe>(TIMEFRAMES.map(t => t.key));

export function isTimeframe(value: unknown): value is Timeframe {
  return typeof value === 'string' && TIMEFRAME_KEYS.has(value as Timeframe);
}

// Cutoff date for the given timeframe. `null` means no filtering.
// Edges without a parseable timestamp are kept only for "All" — otherwise
// we don't know how to bucket them and risk including ancient data in "Last 15d".
export function timeframeCutoff(tf: Timeframe, referenceMs = Date.now()): { sinceMs: number | null; keepNulls: boolean } {
  const days = TIMEFRAMES.find(t => t.key === tf)?.days ?? null;
  if (days == null) return { sinceMs: null, keepNulls: true };
  return { sinceMs: referenceMs - days * 24 * 60 * 60 * 1000, keepNulls: false };
}
