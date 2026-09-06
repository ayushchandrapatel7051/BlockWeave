'use client';

import { useState } from 'react';
import { Plus, Search, Filter, Download, Eye, AlertTriangle } from 'lucide-react';
import { useRouter } from 'next/navigation';

type CaseRow = {
  id: string;
  wallet: string;
  vasp: string;
  risk: number;
  chain: string;
  status: 'active' | 'critical' | 'closed' | 'pending';
  analyst: string;
  created: string;
  lastUpdate: string;
};

export default function CasesPage() {
  const router = useRouter();
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('all');

  const cases: CaseRow[] = [
    {
      id: '2026-CR-0891',
      wallet: '0x74a2f3d8...c19e',
      vasp: 'Binance',
      risk: 73,
      chain: 'ETH',
      status: 'active',
      analyst: 'K. Ito',
      created: '2026-09-02',
      lastUpdate: '2m ago',
    },
    {
      id: '2026-CR-0887',
      wallet: 'bc1qzh4k...9x2p',
      vasp: 'Garantex',
      risk: 94,
      chain: 'BTC',
      status: 'critical',
      analyst: 'M. Rossi',
      created: '2026-09-01',
      lastUpdate: '8m ago',
    },
    {
      id: '2026-CR-0884',
      wallet: 'TQn9Y2...4mLp',
      vasp: 'Huobi',
      risk: 61,
      chain: 'TRX',
      status: 'active',
      analyst: 'A. Sharma',
      created: '2026-08-30',
      lastUpdate: '14m ago',
    },
    {
      id: '2026-CR-0881',
      wallet: '0x9f21e6...8a4d',
      vasp: 'Tornado.cash',
      risk: 88,
      chain: 'ETH',
      status: 'critical',
      analyst: 'S. Chen',
      created: '2026-08-29',
      lastUpdate: '22m ago',
    },
    {
      id: '2026-CR-0879',
      wallet: '0x3c8b1a...2f7c',
      vasp: 'KuCoin',
      risk: 54,
      chain: 'BSC',
      status: 'active',
      analyst: 'J. Dupont',
      created: '2026-08-28',
      lastUpdate: '31m ago',
    },
    {
      id: '2026-CR-0876',
      wallet: 'bc1qam3...7k4v',
      vasp: 'Coinbase',
      risk: 22,
      chain: 'BTC',
      status: 'closed',
      analyst: 'K. Ito',
      created: '2026-08-25',
      lastUpdate: '1h ago',
    },
    {
      id: '2026-CR-0873',
      wallet: '0x8a4d12...f3b9',
      vasp: 'Kraken',
      risk: 45,
      chain: 'ETH',
      status: 'pending',
      analyst: 'M. Rossi',
      created: '2026-08-24',
      lastUpdate: '2h ago',
    },
  ];

  const filteredCases = cases.filter(c => {
    const matchesSearch =
      c.id.toLowerCase().includes(searchQuery.toLowerCase()) ||
      c.wallet.toLowerCase().includes(searchQuery.toLowerCase()) ||
      c.vasp.toLowerCase().includes(searchQuery.toLowerCase());
    const matchesStatus = statusFilter === 'all' || c.status === statusFilter;
    return matchesSearch && matchesStatus;
  });

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'critical':
        return 'var(--crit)';
      case 'active':
        return 'var(--info)';
      case 'pending':
        return 'var(--warn)';
      case 'closed':
        return 'var(--ink-3)';
      default:
        return 'var(--ink-2)';
    }
  };

  const stats = {
    total: cases.length,
    active: cases.filter(c => c.status === 'active').length,
    critical: cases.filter(c => c.status === 'critical').length,
    closed: cases.filter(c => c.status === 'closed').length,
  };

  return (
    <main className="workspace" style={{ gridColumn: '2', gridRow: '2', display: 'block', overflow: 'auto' }}>
      <div className="h-full flex flex-col bg-bg-0">
      <div className="p-6 border-b border-line">
        <h1 className="text-2xl font-bold text-ink-0 mb-6">Case Management</h1>

        <div className="grid grid-cols-4 gap-4 mb-6">
          <div className="panel p-4">
            <div className="text-xs text-ink-3 mb-1">TOTAL CASES</div>
            <div className="text-2xl font-semibold text-ink-0">{stats.total}</div>
          </div>
          <div className="panel p-4">
            <div className="text-xs text-ink-3 mb-1">ACTIVE</div>
            <div className="text-2xl font-semibold text-info">{stats.active}</div>
          </div>
          <div className="panel p-4">
            <div className="text-xs text-ink-3 mb-1">CRITICAL</div>
            <div className="text-2xl font-semibold text-crit">{stats.critical}</div>
          </div>
          <div className="panel p-4">
            <div className="text-xs text-ink-3 mb-1">CLOSED</div>
            <div className="text-2xl font-semibold text-ink-2">{stats.closed}</div>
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
              placeholder="Search cases, wallets, VASPs..."
              value={searchQuery}
              onChange={e => setSearchQuery(e.target.value)}
              className="w-full h-10 pl-10 pr-4 bg-bg-2 border border-line-strong rounded text-sm text-ink-0 outline-none focus:border-accent transition-colors"
            />
          </div>
          <select
            value={statusFilter}
            onChange={e => setStatusFilter(e.target.value)}
            className="h-10 px-4 bg-bg-2 border border-line-strong rounded text-sm text-ink-0 outline-none focus:border-accent"
          >
            <option value="all">All Status</option>
            <option value="active">Active</option>
            <option value="critical">Critical</option>
            <option value="pending">Pending</option>
            <option value="closed">Closed</option>
          </select>
          <button className="mini-button h-10 px-4">
            <Filter size={14} /> Filter
          </button>
          <button className="btn-primary h-10 px-4 flex items-center gap-2">
            <Plus size={16} /> New Case
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-auto custom-scrollbar p-6">
        <div className="panel">
          <table className="w-full">
            <thead className="border-b border-line">
              <tr>
                <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">
                  Risk
                </th>
                <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">
                  Case ID
                </th>
                <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">
                  Wallet
                </th>
                <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">
                  VASP
                </th>
                <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">
                  Chain
                </th>
                <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">
                  Status
                </th>
                <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">
                  Created
                </th>
                <th className="text-left p-4 text-xs font-semibold text-ink-3 uppercase">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody>
              {filteredCases.map(caseItem => (
                <tr
                  key={caseItem.id}
                  className="border-b border-line hover:bg-bg-2 cursor-pointer transition-colors"
                  onClick={() => router.push(`/analysis/${caseItem.id}`)}
                >
                  <td className="p-4">
                    <div className="flex items-center gap-2">
                      <span
                        className={`text-sm font-semibold ${
                          caseItem.risk >= 80
                            ? 'text-crit'
                            : caseItem.risk < 40
                            ? 'text-good'
                            : 'text-warn'
                        }`}
                      >
                        {caseItem.risk}
                      </span>
                      {caseItem.risk >= 80 && <AlertTriangle size={14} color="var(--crit)" />}
                    </div>
                  </td>
                  <td className="p-4">
                    <div className="mono text-sm font-semibold text-ink-0">{caseItem.id}</div>
                    <div className="text-xs text-ink-3">{caseItem.analyst}</div>
                  </td>
                  <td className="p-4">
                    <div className="mono text-xs text-ink-1">{caseItem.wallet}</div>
                  </td>
                  <td className="p-4 text-sm text-ink-1">{caseItem.vasp}</td>
                  <td className="p-4">
                    <span className="chain">{caseItem.chain}</span>
                  </td>
                  <td className="p-4">
                    <span
                      className="px-2 py-1 rounded text-xs font-medium capitalize"
                      style={{
                        color: getStatusColor(caseItem.status),
                        background: `${getStatusColor(caseItem.status)}20`,
                      }}
                    >
                      {caseItem.status}
                    </span>
                  </td>
                  <td className="p-4">
                    <div className="text-xs text-ink-2">{caseItem.created}</div>
                    <div className="text-xs text-ink-3">{caseItem.lastUpdate}</div>
                  </td>
                  <td className="p-4">
                    <div className="flex gap-2">
                      <button
                        className="icon-button"
                        onClick={e => {
                          e.stopPropagation();
                          router.push(`/analysis/${caseItem.id}`);
                        }}
                      >
                        <Eye size={14} />
                      </button>
                      <button
                        className="icon-button"
                        onClick={e => {
                          e.stopPropagation();
                        }}
                      >
                        <Download size={14} />
                      </button>
                    </div>
                  </td>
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
