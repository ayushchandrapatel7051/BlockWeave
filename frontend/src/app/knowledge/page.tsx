'use client';

import { BookOpen, Search, Building2, Shield, Globe } from 'lucide-react';
import { useState } from 'react';

type VASPEntry = {
  id: string;
  name: string;
  type: string;
  country: string;
  riskLevel: 'low' | 'medium' | 'high' | 'critical';
  walletCount: number;
};

export default function KnowledgePage() {
  const [searchQuery, setSearchQuery] = useState('');
  const [filterType, setFilterType] = useState('all');

  const vasps: VASPEntry[] = [
    {
      id: '1',
      name: 'Binance',
      type: 'Exchange',
      country: 'Global',
      riskLevel: 'low',
      walletCount: 1247,
    },
    {
      id: '2',
      name: 'Coinbase',
      type: 'Exchange',
      country: 'United States',
      riskLevel: 'low',
      walletCount: 892,
    },
    {
      id: '3',
      name: 'Tornado.cash',
      type: 'Mixer',
      country: 'Unknown',
      riskLevel: 'critical',
      walletCount: 456,
    },
    {
      id: '4',
      name: 'Garantex',
      type: 'Exchange',
      country: 'Russia',
      riskLevel: 'high',
      walletCount: 234,
    },
    {
      id: '5',
      name: 'Kraken',
      type: 'Exchange',
      country: 'United States',
      riskLevel: 'low',
      walletCount: 678,
    },
  ];

  const filteredVASPs = vasps.filter(vasp => {
    const matchesSearch =
      vasp.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
      vasp.country.toLowerCase().includes(searchQuery.toLowerCase());
    const matchesType = filterType === 'all' || vasp.type.toLowerCase() === filterType;
    return matchesSearch && matchesType;
  });

  const getRiskColor = (level: string) => {
    switch (level) {
      case 'critical':
        return 'var(--crit)';
      case 'high':
        return 'var(--warn)';
      case 'medium':
        return 'var(--info)';
      default:
        return 'var(--good)';
    }
  };

  return (
    <main className="workspace" style={{ gridColumn: '2', gridRow: '2', display: 'block', overflow: 'auto' }}>
      <div className="h-full flex flex-col bg-bg-0">
      <div className="p-6 border-b border-line">
        <h1 className="text-2xl font-bold text-ink-0 mb-6 flex items-center gap-3">
          <BookOpen size={28} color="var(--accent)" />
          Knowledge Base
        </h1>

        <div className="grid grid-cols-3 gap-4 mb-6">
          <div className="panel p-4">
            <div className="flex items-center gap-3 mb-2">
              <Building2 size={18} color="var(--accent)" />
              <div className="text-xs text-ink-3">TRACKED VASPs</div>
            </div>
            <div className="text-2xl font-semibold text-ink-0">{vasps.length}</div>
          </div>
          <div className="panel p-4">
            <div className="flex items-center gap-3 mb-2">
              <Shield size={18} color="var(--crit)" />
              <div className="text-xs text-ink-3">HIGH RISK</div>
            </div>
            <div className="text-2xl font-semibold text-crit">
              {vasps.filter(v => v.riskLevel === 'high' || v.riskLevel === 'critical').length}
            </div>
          </div>
          <div className="panel p-4">
            <div className="flex items-center gap-3 mb-2">
              <Globe size={18} color="var(--info)" />
              <div className="text-xs text-ink-3">COUNTRIES</div>
            </div>
            <div className="text-2xl font-semibold text-ink-0">
              {new Set(vasps.map(v => v.country)).size}
            </div>
          </div>
        </div>

        <div className="flex gap-3">
          <div className="flex-1 relative">
            <Search
              size={16}
              className="absolute left-3 top-1/2 -translate-y-1/2 text-ink-3"
            />
            <input
              type="text"
              placeholder="Search VASPs, entities..."
              value={searchQuery}
              onChange={e => setSearchQuery(e.target.value)}
              className="w-full h-10 pl-10 pr-4 bg-bg-2 border border-line-strong rounded text-sm text-ink-0 outline-none focus:border-accent transition-colors"
            />
          </div>
          <select
            value={filterType}
            onChange={e => setFilterType(e.target.value)}
            className="h-10 px-4 bg-bg-2 border border-line-strong rounded text-sm text-ink-0 outline-none focus:border-accent"
          >
            <option value="all">All Types</option>
            <option value="exchange">Exchange</option>
            <option value="mixer">Mixer</option>
            <option value="wallet">Wallet Provider</option>
          </select>
        </div>
      </div>

      <div className="flex-1 overflow-auto custom-scrollbar p-6">
        <div className="panel">
          <table className="w-full">
            <thead className="border-b border-line">
              <tr>
                <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">
                  Name
                </th>
                <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">
                  Type
                </th>
                <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">
                  Country
                </th>
                <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">
                  Risk Level
                </th>
                <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">
                  Known Wallets
                </th>
              </tr>
            </thead>
            <tbody>
              {filteredVASPs.map(vasp => (
                <tr
                  key={vasp.id}
                  className="border-b border-line hover:bg-bg-2 cursor-pointer transition-colors"
                >
                  <td className="p-4">
                    <div className="font-semibold text-ink-0">{vasp.name}</div>
                  </td>
                  <td className="p-4 text-sm text-ink-1">{vasp.type}</td>
                  <td className="p-4 text-sm text-ink-1">{vasp.country}</td>
                  <td className="p-4">
                    <span
                      className="px-2 py-1 rounded text-xs font-medium capitalize"
                      style={{
                        color: getRiskColor(vasp.riskLevel),
                        background: `${getRiskColor(vasp.riskLevel)}20`,
                      }}
                    >
                      {vasp.riskLevel}
                    </span>
                  </td>
                  <td className="p-4 text-sm text-ink-1 mono">{vasp.walletCount}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      </div>
    </main>
  );
}
