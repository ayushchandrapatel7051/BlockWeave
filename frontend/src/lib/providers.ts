import type { Timeframe } from './timeframe';

export type MapScope = 'case' | 'analysis';

export function mapHref(scope: MapScope, id: string, timeframe?: Timeframe) {
  const params = new URLSearchParams({ [scope]: id });
  if (timeframe) params.set('timeframe', timeframe);
  return `/map?${params}`;
}

export type VASPLocation = {
  id: string;
  name: string;
  country: string;
  city: string;
  lat: number;
  lng: number;
  riskLevel: 'low' | 'medium' | 'high' | 'critical';
  transactions: number;
  volume: number;
};

// Illustrative map entries. The VASP registry API is the source for observed attribution.
export const providers: VASPLocation[] = [
  { id: '1', name: 'Binance', country: 'Malta', city: 'Valletta', lat: 35.9, lng: 14.5, riskLevel: 'low', transactions: 15420, volume: 234.5 },
  { id: '2', name: 'Coinbase', country: 'United States', city: 'San Francisco', lat: 37.77, lng: -122.41, riskLevel: 'low', transactions: 12300, volume: 189.2 },
  { id: '3', name: 'Garantex', country: 'Russia', city: 'Moscow', lat: 55.75, lng: 37.62, riskLevel: 'high', transactions: 3450, volume: 78.4 },
  { id: '4', name: 'Huobi', country: 'Singapore', city: 'Singapore', lat: 1.35, lng: 103.82, riskLevel: 'medium', transactions: 8900, volume: 156.7 },
  { id: '5', name: 'Kraken', country: 'United States', city: 'San Francisco', lat: 37.78, lng: -122.39, riskLevel: 'low', transactions: 7800, volume: 134.2 },
  { id: '6', name: 'KuCoin', country: 'Seychelles', city: 'Victoria', lat: -4.62, lng: 55.45, riskLevel: 'medium', transactions: 6200, volume: 98.3 },
  { id: '7', name: 'WazirX', country: 'India', city: 'Mumbai', lat: 19.08, lng: 72.88, riskLevel: 'low', transactions: 5400, volume: 67.8 },
  { id: '8', name: 'Bitfinex', country: 'British Virgin Islands', city: 'Road Town', lat: 18.43, lng: -64.62, riskLevel: 'medium', transactions: 4900, volume: 112.5 },
];
