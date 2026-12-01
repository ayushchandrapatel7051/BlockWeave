import axios from 'axios';

const watchlist = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000',
  timeout: 15000,
});

export interface WatchlistWallet {
  id: string;
  address: string;
  chain: string;
  label: string | null;
  analysis_id: string | null;
  risk_score: number | null;
  analyzed_at: string | null;
  last_activity: string | null;
  created_at: string;
  updated_at: string;
}

type SaveWallet = Pick<WatchlistWallet, 'address' | 'chain'> & {
  label?: string;
  analysis_id?: string;
};

export async function listWatchlist(wallet?: Pick<SaveWallet, 'address' | 'chain'>, signal?: AbortSignal) {
  const response = await watchlist.get<WatchlistWallet[]>('/api/v1/watchlist', { params: wallet, signal });
  return response.data;
}

export async function saveWatchWallet(wallet: SaveWallet) {
  const response = await watchlist.post<WatchlistWallet>('/api/v1/watchlist', wallet);
  return response.data;
}

export async function removeWatchWallet(id: string) {
  await watchlist.delete(`/api/v1/watchlist/${encodeURIComponent(id)}`);
}

export function watchlistError(error: unknown, fallback: string) {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === 'string') return detail;
  }
  return fallback;
}
