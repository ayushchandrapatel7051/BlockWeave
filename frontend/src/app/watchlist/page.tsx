'use client';

import { useEffect, useState, type FormEvent } from 'react';
import Link from 'next/link';
import { AlertTriangle, ArrowUpRight, Eye, Plus, RefreshCw, Search, Trash2 } from 'lucide-react';
import { DataSource, formatDataTime } from '@/components/layout/DataSource';
import { WorkspaceHeader, WorkspaceMetrics } from '@/components/layout/WorkspaceHeader';
import { listWatchlist, removeWatchWallet, saveWatchWallet, watchlistError, type WatchlistWallet } from '@/lib/watchlist';

export default function WatchlistPage() {
  const [wallets, setWallets] = useState<WatchlistWallet[] | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [checkedAt, setCheckedAt] = useState<string>();
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string>();
  const [actionError, setActionError] = useState<string>();
  const [feedback, setFeedback] = useState<string>();
  const [adding, setAdding] = useState(false);
  const [saving, setSaving] = useState(false);
  const [removing, setRemoving] = useState<string>();

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setLoadError(undefined);
    listWatchlist(undefined, controller.signal)
      .then(records => {
        if (controller.signal.aborted) return;
        setWallets(records);
        setCheckedAt(new Date().toISOString());
      })
      .catch(() => {
        if (!controller.signal.aborted) setLoadError('Could not load the saved wallets.');
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [refresh]);

  const query = searchQuery.trim().toLowerCase();
  const filteredWallets = wallets?.filter(item => [item.address, item.label, item.chain].some(value => value?.toLowerCase().includes(query))) ?? [];

  async function submitWallet(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setSaving(true);
    setActionError(undefined);
    setFeedback(undefined);
    try {
      const label = String(form.get('label')).trim();
      const wallet = await saveWatchWallet({ address: String(form.get('address')), chain: String(form.get('chain')), label: label || undefined });
      setAdding(false);
      setWallets(prev => prev ? [wallet, ...prev.filter(item => item.id !== wallet.id)] : [wallet]);
      setFeedback('Wallet is on the watchlist.');
      setRefresh(value => value + 1);
    } catch (error) {
      setActionError(watchlistError(error, 'Could not save the wallet. Try again.'));
    } finally {
      setSaving(false);
    }
  }

  async function deleteWallet(wallet: WatchlistWallet) {
    setActionError(undefined);
    setFeedback(undefined);
    setRemoving(wallet.id);
    try {
      await removeWatchWallet(wallet.id);
      setWallets(prev => prev?.filter(item => item.id !== wallet.id) ?? null);
      setFeedback('Wallet removed from the watchlist.');
      setRefresh(value => value + 1);
    } catch (error) {
      setActionError(watchlistError(error, 'Could not remove the wallet. Try again.'));
    } finally {
      setRemoving(undefined);
    }
  }

  return (
    <main className="workspace-page custom-scrollbar">
      <div className="workspace-content">
        <WorkspaceHeader
          icon={Eye}
          title="Watchlist"
          description="Save wallets and revisit the risk findings from their linked analyses."
          actions={<><button type="button" className="btn-secondary" disabled={loading} onClick={() => setRefresh(value => value + 1)}><RefreshCw size={14} /> Refresh</button><button type="button" className="btn-primary" aria-expanded={adding} onClick={() => setAdding(value => !value)}><Plus size={14} /> Add wallet</button></>}
        />
        <DataSource source="Workspace database" updatedAt={checkedAt} detail="Risk and activity come from linked wallet analyses." />
        <WorkspaceMetrics metrics={[
          { label: 'Saved wallets', value: wallets?.length ?? '—' },
          { label: 'Critical risk', value: wallets?.filter(item => item.risk_score !== null && item.risk_score >= 80).length ?? '—', tone: 'crit' },
          { label: 'Networks', value: wallets ? new Set(wallets.map(item => item.chain)).size : '—' },
        ]} />
        {adding && (
          <form className="panel mb-4 p-4" onSubmit={submitWallet}>
            <div className="mb-3 font-semibold">Add a wallet to the watchlist</div>
            <div className="grid gap-3 md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_auto] md:items-end">
              <label className="flex min-w-0 flex-col gap-2 text-xs text-ink-1">Wallet address<input name="address" className="themed-input" required maxLength={255} /></label>
              <label className="flex flex-col gap-2 text-xs text-ink-1">Network<select name="chain" className="themed-select"><option value="ethereum">Ethereum</option><option value="bitcoin">Bitcoin</option><option value="tron">Tron</option></select></label>
              <label className="flex min-w-0 flex-col gap-2 text-xs text-ink-1">Label (optional)<input name="label" className="themed-input" maxLength={160} /></label>
              <button type="submit" className="btn-primary" disabled={saving}>{saving ? 'Saving…' : 'Save wallet'}</button>
            </div>
          </form>
        )}
        {loadError && <div className="workspace-callout mb-4" role="alert"><AlertTriangle size={16} />{loadError}<button className="btn-secondary" onClick={() => setRefresh(value => value + 1)}>Retry</button></div>}
        {actionError && <div className="workspace-callout mb-4" role="alert"><AlertTriangle size={16} />{actionError}</div>}
        {feedback && <div className="workspace-callout workspace-callout-info mb-4" role="status">{feedback}</div>}
        <div className="workspace-toolbar mb-4">
          <div className="workspace-search">
            <Search size={16} aria-hidden="true" />
            <input type="search" aria-label="Search watchlist" placeholder="Search by wallet, label, or network…" value={searchQuery} onChange={event => setSearchQuery(event.target.value)} className="themed-input" />
          </div>
        </div>
        <section className="panel" aria-labelledby="watchlist-title" aria-busy={loading}>
          <div className="panel-header">
            <h2 id="watchlist-title" className="panel-title">Watched addresses{wallets && ` (${filteredWallets.length})`}</h2>
          </div>
          {filteredWallets.length ? (
            <div className="workspace-table-scroll">
              <table className="workspace-table text-left">
                <thead className="text-xs">
                  <tr>
                    <th scope="col">Wallet</th>
                    <th scope="col">Network</th>
                    <th scope="col">Risk score</th>
                    <th scope="col">Last analyzed</th>
                    <th scope="col">Last observed activity</th>
                    <th scope="col">Date added</th>
                    <th scope="col">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredWallets.map(item => {
                    const score = item.risk_score;
                    const tone = score === null ? 'var(--ink-2)' : score >= 80 ? 'var(--crit)' : score >= 60 ? 'var(--warn)' : 'var(--good)';
                    const graphUrl = item.analysis_id
                      ? `/graph?analysis=${encodeURIComponent(item.analysis_id)}`
                      : item.chain === 'ethereum' ? `/graph?wallet=${encodeURIComponent(item.address)}` : null;
                    return (
                      <tr key={item.id}>
                        <td>
                          {item.label && <div className="max-w-64 break-words font-semibold">{item.label}</div>}
                          <div className="mono mt-1 text-xs text-ink-1">{item.address}</div>
                        </td>
                        <td><span className="chain mono capitalize">{item.chain}</span></td>
                        <td className="whitespace-nowrap">
                          {score !== null && <span className="risk-bar" aria-hidden="true"><i style={{ width: `${score}%`, background: tone }} /></span>}
                          <span className="mono" style={{ color: tone }}>{score === null ? '—' : `${score}/100`}</span>
                        </td>
                        <td className="mono whitespace-nowrap text-ink-1">{item.analyzed_at ? formatDataTime(item.analyzed_at) : '—'}</td>
                        <td className="mono whitespace-nowrap text-ink-1">{item.last_activity ? formatDataTime(item.last_activity) : '—'}</td>
                        <td className="mono whitespace-nowrap text-ink-1">{formatDataTime(item.created_at)}</td>
                        <td>
                          <div className="flex items-center gap-2 whitespace-nowrap">
                            {graphUrl && <Link className="mini-button" href={graphUrl}>{item.analysis_id ? 'Open graph' : 'Analyze'} <ArrowUpRight size={12} /></Link>}
                            <button className="mini-button" type="button" aria-label={`Remove ${item.label || item.address} from watchlist`} disabled={Boolean(removing)} onClick={() => void deleteWallet(item)}><Trash2 size={14} /></button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="workspace-empty">
              <Eye size={24} aria-hidden="true" />
              <strong>{loading ? 'Loading saved wallets…' : !wallets ? 'Watchlist unavailable' : wallets.length ? 'No wallets match your search' : 'No watched wallets yet'}</strong>
              {wallets?.length ? <button className="btn-secondary" onClick={() => setSearchQuery('')}>Clear search</button> : wallets && <p className="text-xs text-ink-1">Add a wallet here or save it directly from a wallet analysis.</p>}
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
