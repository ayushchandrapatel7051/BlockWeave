'use client';

import { useEffect, useState } from 'react';
import { DataSource } from '@/components/layout/DataSource';
import { WorkspaceHeader, WorkspaceMetrics } from '@/components/layout/WorkspaceHeader';
import { Activity, Pause, Play, ArrowRight, AlertCircle, ArrowUpRight, ArrowDownRight, AlertTriangle } from 'lucide-react';

type FeedItem = {
  id: string;
  timestamp: Date;
  type: 'transfer' | 'deposit' | 'withdrawal' | 'mixer' | 'alert';
  from: string;
  to: string;
  amount: number;
  currency: string;
  risk: number;
  chain: string;
};

const eventTypes: FeedItem['type'][] = ['transfer', 'deposit', 'withdrawal', 'mixer', 'alert'];

function generateSimulatedEvent(): FeedItem {
  const chain = ['ETH', 'BTC', 'TRX'][Math.floor(Math.random() * 3)];
  return {
    id: crypto.randomUUID?.() ?? `${Date.now()}-${Math.random()}`,
    timestamp: new Date(),
    type: eventTypes[Math.floor(Math.random() * eventTypes.length)],
    from: `0x${Math.random().toString(16).slice(2, 10)}...${Math.random().toString(16).slice(2, 6)}`,
    to: `0x${Math.random().toString(16).slice(2, 10)}...${Math.random().toString(16).slice(2, 6)}`,
    amount: Math.random() * 10,
    currency: { ETH: 'ETH', BTC: 'BTC', TRX: 'USDT' }[chain] ?? 'ETH',
    risk: Math.floor(Math.random() * 100),
    chain,
  };
}

export default function FeedsPage() {
  const [isPaused, setIsPaused] = useState(false);
  const [feeds, setFeeds] = useState<FeedItem[]>([]);
  const [filter, setFilter] = useState<'all' | 'high-risk' | 'mixer'>('all');

  useEffect(() => {
    setFeeds(Array.from({ length: 10 }, generateSimulatedEvent));
  }, []);

  useEffect(() => {
    if (isPaused) return;
    const interval = setInterval(() => {
      const event = generateSimulatedEvent();
      setFeeds(previous => [event, ...previous].slice(0, 50));
    }, 2000);
    return () => clearInterval(interval);
  }, [isPaused]);

  const filteredFeeds = feeds.filter(feed => {
    if (filter === 'all') return true;
    if (filter === 'high-risk') return feed.risk >= 70;
    if (filter === 'mixer') return feed.type === 'mixer';
    return true;
  });

  const formatTimestamp = (date: Date) => {
    const diff = Date.now() - date.getTime();
    const seconds = Math.floor(diff / 1000);
    if (seconds < 60) return `${seconds}s`;
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60) return `${minutes}m`;
    const hours = Math.floor(minutes / 60);
    return `${hours}h`;
  };

  const getTypeIcon = (type: string) => {
    switch (type) {
      case 'deposit':
        return <ArrowDownRight size={16} />;
      case 'withdrawal':
        return <ArrowUpRight size={16} />;
      case 'mixer':
        return <AlertTriangle size={16} />;
      case 'alert':
        return <AlertCircle size={16} />;
      default:
        return <ArrowRight size={16} />;
    }
  };

  const stats = {
    total: feeds.length,
    highRisk: feeds.filter(f => f.risk >= 70).length,
    mixers: feeds.filter(f => f.type === 'mixer').length,
  };

  const filters = [
    { value: 'all', label: 'All', count: stats.total },
    { value: 'high-risk', label: 'High risk', count: stats.highRisk },
    { value: 'mixer', label: 'Mixers', count: stats.mixers },
  ] as const;

  return (
    <main className="workspace-page custom-scrollbar">
      <div className="workspace-content">
        <WorkspaceHeader
          icon={Activity}
          title="Transaction Feed"
          description="Simulated transactions, alerts, and mixer activity."
          actions={
            <>
              <span className={isPaused ? 'text-ink-2 mono' : 'text-warn mono'}>
                {isPaused ? 'Paused' : 'Simulation running'}
              </span>
              <button className="btn-secondary" onClick={() => setIsPaused(!isPaused)}>
                {isPaused ? <Play size={12} /> : <Pause size={12} />}
                {isPaused ? 'Resume' : 'Pause'}
              </button>
            </>
          }
        />
        <DataSource source="Simulated data" sample updatedAt={feeds[0]?.timestamp.toISOString()} timeLabel="Last generated" detail="Events, risk scores, and reference prices are generated for this preview." />
        <WorkspaceMetrics metrics={[
          { label: 'Transactions', value: stats.total },
          { label: 'High risk', value: stats.highRisk, tone: 'crit' },
          { label: 'Mixer activity', value: stats.mixers, tone: 'warn' },
          { label: 'Average risk', value: feeds.length ? Math.round(feeds.reduce((acc, feed) => acc + feed.risk, 0) / feeds.length) : '—' },
        ]} />
        <section className="panel" aria-labelledby="transactions-title">
          <div className="panel-header flex-wrap py-2">
            <h2 id="transactions-title" className="panel-title"><i className="tick" aria-hidden="true">◆</i> Recent simulated events</h2>
            <div className="workspace-actions" role="group" aria-label="Filter transactions">
              {filters.map(({ value, label, count }) => (
                <button
                  key={value}
                  className={`mini-button ${filter === value ? 'active' : ''}`}
                  onClick={() => setFilter(value)}
                  aria-pressed={filter === value}
                >{label} ({count})</button>
              ))}
            </div>
          </div>
          {filteredFeeds.length ? (
            <ul className="divide-y divide-line">
              {filteredFeeds.map(feed => {
                const tone = feed.risk >= 80 ? 'var(--crit)' : feed.risk >= 60 ? 'var(--warn)' : 'var(--good)';
                const usd = feed.amount * (feed.currency === 'BTC' ? 40000 : feed.currency === 'ETH' ? 2500 : 1);
                return (
                  <li key={feed.id} className="feed-row hover:bg-bg-2">
                    <span className="feed-icon" style={{ color: tone }}>{getTypeIcon(feed.type)}</span>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                        <strong className="capitalize">{feed.type}</strong>
                        <span className="chain text-warn">Simulated</span>
                        <span className="chain mono">{feed.chain}</span>
                        <span className="mono text-xs text-ink-2">{formatTimestamp(feed.timestamp)} ago</span>
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-x-2 text-ink-1">
                        <span className="mono">{feed.from}</span>
                        <ArrowRight size={12} aria-label="to" />
                        <span className="mono">{feed.to}</span>
                      </div>
                    </div>
                    <div className="feed-amount">
                      <strong className="mono">{feed.amount.toFixed(4)} {feed.currency}</strong>
                      <div className="text-xs text-ink-2">≈ ${usd.toFixed(2)}</div>
                    </div>
                    <span className="feed-risk mono" style={{ color: tone }}>Risk {feed.risk}</span>
                  </li>
                );
              })}
            </ul>
          ) : (
            <div className="workspace-empty">
              <Activity size={24} />
              <strong>{filter === 'all' ? 'Waiting for transactions' : 'No matching transactions'}</strong>
              {filter !== 'all' && <button className="btn-secondary" onClick={() => setFilter('all')}>Show all transactions</button>}
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
