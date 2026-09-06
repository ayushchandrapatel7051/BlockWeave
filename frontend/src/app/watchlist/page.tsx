'use client';

import { Eye, Plus, Search, Trash2 } from 'lucide-react';
import { useState } from 'react';

type WatchlistItem = {
  id: string;
  address: string;
  label: string;
  chain: string;
  riskScore: number;
  addedDate: string;
  lastActivity: string;
};

export default function WatchlistPage() {
  const [searchQuery, setSearchQuery] = useState('');

  const watchlist: WatchlistItem[] = [
    {
      id: '1',
      address: '0x74a2f3d8...c19e',
      label: 'High-risk mixer user',
      chain: 'ETH',
      riskScore: 73,
      addedDate: '2026-09-01',
      lastActivity: '2m ago',
    },
    {
      id: '2',
      address: 'bc1qzh4k...9x2p',
      label: 'Sanctioned entity wallet',
      chain: 'BTC',
      riskScore: 94,
      addedDate: '2026-08-28',
      lastActivity: '15m ago',
    },
    {
      id: '3',
      address: '0x9f21e6...8a4d',
      label: 'Tornado.cash user',
      chain: 'ETH',
      riskScore: 88,
      addedDate: '2026-08-25',
      lastActivity: '1h ago',
    },
  ];

  const filteredWatchlist = watchlist.filter(
    item =>
      item.address.toLowerCase().includes(searchQuery.toLowerCase()) ||
      item.label.toLowerCase().includes(searchQuery.toLowerCase())
  );

  return (
    <main className="workspace" style={{ gridColumn: '2', gridRow: '2', display: 'block', overflow: 'auto' }}>
      <div className="h-full flex flex-col bg-bg-0">
      <div className="p-6 border-b border-line">
        <h1 className="text-2xl font-bold text-ink-0 mb-6 flex items-center gap-3">
          <Eye size={28} color="var(--accent)" />
          Watchlist
        </h1>

        <div className="flex gap-3 mb-4">
          <div className="flex-1 relative">
            <Search
              size={16}
              className="absolute left-3 top-1/2 -translate-y-1/2 text-ink-3"
            />
            <input
              type="text"
              placeholder="Search watchlist..."
              value={searchQuery}
              onChange={e => setSearchQuery(e.target.value)}
              className="w-full h-10 pl-10 pr-4 bg-bg-2 border border-line-strong rounded text-sm text-ink-0 outline-none focus:border-accent transition-colors"
            />
          </div>
          <button className="btn-primary h-10 px-4 flex items-center gap-2">
            <Plus size={16} /> Add to Watchlist
          </button>
        </div>

        <div className="text-sm text-ink-2">
          Monitoring <span className="font-semibold text-accent">{watchlist.length}</span>{' '}
          addresses for suspicious activity
        </div>
      </div>

      <div className="flex-1 overflow-auto custom-scrollbar p-6">
        {filteredWatchlist.length === 0 ? (
          <div className="empty-state h-64">
            <Eye size={48} color="var(--ink-3)" />
            <p className="mt-4">No watched addresses</p>
            <p className="text-xs text-ink-3 mt-2">
              Add wallets to monitor for real-time activity
            </p>
          </div>
        ) : (
          <div className="grid gap-4">
            {filteredWatchlist.map(item => (
              <div
                key={item.id}
                className="panel p-4 hover:border-accent transition-colors cursor-pointer"
              >
                <div className="flex items-start justify-between mb-3">
                  <div className="flex-1">
                    <div className="flex items-center gap-3 mb-2">
                      <h3 className="font-semibold text-ink-0">{item.label}</h3>
                      <span className="chain">{item.chain}</span>
                    </div>
                    <div className="mono text-xs text-ink-2">{item.address}</div>
                  </div>
                  <button className="icon-button text-crit hover:bg-bg-3">
                    <Trash2 size={14} />
                  </button>
                </div>

                <div className="flex items-center gap-6 text-xs">
                  <div>
                    <span className="text-ink-3">Risk Score: </span>
                    <span
                      className={`font-semibold ${
                        item.riskScore >= 80
                          ? 'text-crit'
                          : item.riskScore >= 60
                          ? 'text-warn'
                          : 'text-good'
                      }`}
                    >
                      {item.riskScore}/100
                    </span>
                  </div>
                  <div>
                    <span className="text-ink-3">Added: </span>
                    <span className="text-ink-1">{item.addedDate}</span>
                  </div>
                  <div>
                    <span className="text-ink-3">Last Activity: </span>
                    <span className="text-ink-1">{item.lastActivity}</span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
      </div>
    </main>
  );
}
