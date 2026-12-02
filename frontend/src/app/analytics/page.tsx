'use client';

import { ArrowUpRight, BarChart3, TrendingUp, TrendingDown } from 'lucide-react';
import Link from 'next/link';
import { DataSource } from '@/components/layout/DataSource';
import { WorkspaceHeader, WorkspaceMetrics } from '@/components/layout/WorkspaceHeader';

export default function AnalyticsPage() {
  const stats = {
    totalCases: { value: 127, change: 12 },
    avgResolutionTime: { value: '4.2h', change: -8 },
    attributionRate: { value: 87.3, change: 2.1 },
    totalVolume: { value: 2.4, change: 15.3 },
  };

  const weeklyTrend = [
    { day: 'Mon', cases: 18 },
    { day: 'Tue', cases: 22 },
    { day: 'Wed', cases: 19 },
    { day: 'Thu', cases: 25 },
    { day: 'Fri', cases: 21 },
    { day: 'Sat', cases: 12 },
    { day: 'Sun', cases: 10 },
  ];

  const maxCases = Math.max(...weeklyTrend.map(d => d.cases));

  const topVASPs = [
    { name: 'Binance', cases: 34, volume: 856.2, risk: 18, change: 5 },
    { name: 'Coinbase', cases: 28, volume: 723.5, risk: 12, change: -2 },
    { name: 'Kraken', cases: 19, volume: 542.8, risk: 15, change: 3 },
    { name: 'Tornado.cash', cases: 15, volume: 389.4, risk: 94, change: 8 },
    { name: 'Huobi', cases: 12, volume: 298.7, risk: 45, change: 1 },
    { name: 'KuCoin', cases: 11, volume: 256.3, risk: 38, change: -1 },
  ];

  const casesByChain = [
    { chain: 'ETH', count: 52, percentage: 41 },
    { chain: 'BTC', count: 38, percentage: 30 },
    { chain: 'TRX', count: 21, percentage: 17 },
    { chain: 'BSC', count: 16, percentage: 12 },
  ];

  return (
    <main className="workspace-page custom-scrollbar">
      <div className="workspace-content">
        <WorkspaceHeader
          icon={BarChart3}
          title="Analytics"
          description="Sample investigation volumes, attribution rates, and service provider activity."
          actions={<Link href="/visualizations" className="btn-secondary">Open visualizations <ArrowUpRight size={14} /></Link>}
        />
        <DataSource source="Sample analytics" sample detail="Illustrative case records and figures. This snapshot does not refresh." />
        <WorkspaceMetrics metrics={[
          { label: 'Total cases', value: stats.totalCases.value, detail: `+${stats.totalCases.change}% from last period` },
          { label: 'Avg. resolution', value: stats.avgResolutionTime.value, detail: `${Math.abs(stats.avgResolutionTime.change)}% faster` },
          { label: 'Attribution rate', value: `${stats.attributionRate.value}%`, detail: `+${stats.attributionRate.change} percentage points`, tone: 'good' },
          { label: 'Total volume', value: `$${stats.totalVolume.value}M`, detail: `+${stats.totalVolume.change}% from last period` },
        ]} />
        <div className="analytics-grid mb-4">
          <section className="panel" aria-labelledby="case-trend-title">
            <div className="panel-header">
              <h2 id="case-trend-title" className="panel-title"><i className="tick" aria-hidden="true">◆</i> Case activity trend</h2>
              <span className="chain mono">7 DAYS</span>
            </div>
            <ul className="case-chart" aria-label="Cases by day">
              {weeklyTrend.map(day => (
                <li key={day.day}>
                  <div className="case-chart-track">
                    <div className="case-chart-bar" style={{ height: `${day.cases / maxCases * 100}%` }}>
                      <span className="mono">{day.cases}</span>
                    </div>
                  </div>
                  <span className="text-xs text-ink-1">{day.day}</span>
                </li>
              ))}
            </ul>
          </section>
          <section className="panel" aria-labelledby="chain-title">
            <div className="panel-header">
              <h2 id="chain-title" className="panel-title"><i className="tick" aria-hidden="true">◆</i> Cases by network</h2>
            </div>
            <ul className="grid flex-1 content-center gap-4 p-4">
              {casesByChain.map(item => (
                <li key={item.chain}>
                  <div className="mb-1 flex items-center justify-between gap-2">
                    <span className="chain mono">{item.chain}</span>
                    <span className="mono text-xs text-ink-1">{item.count} · {item.percentage}%</span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded bg-bg-3" aria-hidden="true">
                    <div className="h-full rounded bg-accent" style={{ width: `${item.percentage}%` }} />
                  </div>
                </li>
              ))}
            </ul>
          </section>
        </div>
        <section className="panel" aria-labelledby="vasp-activity-title">
          <div className="panel-header">
            <h2 id="vasp-activity-title" className="panel-title"><i className="tick" aria-hidden="true">◆</i> Top VASPs by activity</h2>
          </div>
          <div className="workspace-table-scroll">
            <table className="workspace-table text-right">
              <thead className="text-xs">
                <tr>
                  <th scope="col" className="text-left">VASP</th>
                  <th scope="col">Cases</th>
                  <th scope="col">Volume</th>
                  <th scope="col">Risk</th>
                  <th scope="col">Trend</th>
                </tr>
              </thead>
              <tbody>
                {topVASPs.map(vasp => (
                  <tr key={vasp.name}>
                    <th scope="row" className="text-left font-semibold">{vasp.name}</th>
                    <td className="mono text-ink-1">{vasp.cases}</td>
                    <td className="mono text-ink-1">${vasp.volume.toFixed(1)}K</td>
                    <td className="mono" style={{ color: vasp.risk >= 80 ? 'var(--crit)' : vasp.risk >= 60 ? 'var(--warn)' : 'var(--good)' }}>
                      {vasp.risk}
                    </td>
                    <td>
                      <span className="mono inline-flex items-center gap-1" style={{ color: vasp.change > 0 ? 'var(--good)' : 'var(--crit)' }}>
                        {vasp.change > 0 ? <TrendingUp size={12} /> : <TrendingDown size={12} />}
                        {vasp.change > 0 ? '+' : ''}{vasp.change}%
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </main>
  );
}
