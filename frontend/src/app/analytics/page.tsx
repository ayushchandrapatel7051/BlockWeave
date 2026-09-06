'use client';

import { useState } from 'react';
import { BarChart3, TrendingUp, TrendingDown, Activity, Shield, DollarSign, Calendar, Users, AlertTriangle, CheckCircle2 } from 'lucide-react';

export default function AnalyticsPage() {
  const [timeRange, setTimeRange] = useState<'24h' | '7d' | '30d' | '90d'>('7d');

  const stats = {
    totalCases: { value: 127, change: 12, trend: 'up' as const },
    avgResolutionTime: { value: '4.2h', change: -8, trend: 'down' as const },
    attributionRate: { value: 87.3, change: 2.1, trend: 'up' as const },
    totalVolume: { value: 2.4, change: 15.3, trend: 'up' as const },
  };

  const weeklyTrend = [
    { day: 'Mon', cases: 18, alerts: 3, volume: 342 },
    { day: 'Tue', cases: 22, alerts: 5, volume: 428 },
    { day: 'Wed', cases: 19, alerts: 2, volume: 389 },
    { day: 'Thu', cases: 25, alerts: 7, volume: 512 },
    { day: 'Fri', cases: 21, alerts: 4, volume: 445 },
    { day: 'Sat', cases: 12, alerts: 1, volume: 234 },
    { day: 'Sun', cases: 10, alerts: 1, volume: 198 },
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
    { chain: 'ETH', count: 52, percentage: 41, color: '#627eea' },
    { chain: 'BTC', count: 38, percentage: 30, color: '#f7931a' },
    { chain: 'TRX', count: 21, percentage: 17, color: '#ef0027' },
    { chain: 'BSC', count: 16, percentage: 12, color: '#f3ba2f' },
  ];

  return (
    <main className="workspace" style={{ gridColumn: '2', gridRow: '2', display: 'flex', flexDirection: 'column' }}>
      {/* Header */}
      <div style={{ padding: '24px 32px', borderBottom: '1px solid var(--line)' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '24px' }}>
          <div>
            <h1 style={{ fontSize: '28px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '4px' }}>
              Analytics Dashboard
            </h1>
            <p style={{ fontSize: '13px', color: 'var(--ink-3)' }}>
              Real-time insights and performance metrics
            </p>
          </div>
          <div style={{ display: 'flex', gap: '8px' }}>
            {(['24h', '7d', '30d', '90d'] as const).map(range => (
              <button
                key={range}
                className={`mini-button ${timeRange === range ? 'active' : ''}`}
                onClick={() => setTimeRange(range)}
                style={{ minWidth: '60px' }}
              >
                {range}
              </button>
            ))}
          </div>
        </div>

        {/* Key Metrics */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '16px' }}>
          <div className="panel" style={{ padding: '20px', border: '1px solid var(--line)', background: 'var(--bg-1)' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
              <span style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', letterSpacing: '0.05em' }}>
                TOTAL CASES
              </span>
              <div style={{ width: '32px', height: '32px', borderRadius: '8px', background: 'rgba(245, 165, 36, 0.1)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                <Activity size={16} color="var(--accent)" />
              </div>
            </div>
            <div style={{ fontSize: '32px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '8px' }}>
              {stats.totalCases.value}
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: 'var(--good)' }}>
              <TrendingUp size={14} />
              <span>+{stats.totalCases.change}% from last period</span>
            </div>
          </div>

          <div className="panel" style={{ padding: '20px', border: '1px solid var(--line)', background: 'var(--bg-1)' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
              <span style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', letterSpacing: '0.05em' }}>
                AVG RESOLUTION
              </span>
              <div style={{ width: '32px', height: '32px', borderRadius: '8px', background: 'rgba(107, 163, 255, 0.1)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                <Calendar size={16} color="var(--info)" />
              </div>
            </div>
            <div style={{ fontSize: '32px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '8px' }}>
              {stats.avgResolutionTime.value}
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: 'var(--good)' }}>
              <TrendingDown size={14} />
              <span>{stats.avgResolutionTime.change}% faster</span>
            </div>
          </div>

          <div className="panel" style={{ padding: '20px', border: '1px solid var(--line)', background: 'var(--bg-1)' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
              <span style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', letterSpacing: '0.05em' }}>
                ATTRIBUTION RATE
              </span>
              <div style={{ width: '32px', height: '32px', borderRadius: '8px', background: 'rgba(87, 199, 138, 0.1)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                <CheckCircle2 size={16} color="var(--good)" />
              </div>
            </div>
            <div style={{ fontSize: '32px', fontWeight: '600', color: 'var(--good)', marginBottom: '8px' }}>
              {stats.attributionRate.value}%
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: 'var(--good)' }}>
              <TrendingUp size={14} />
              <span>+{stats.attributionRate.change}pt increase</span>
            </div>
          </div>

          <div className="panel" style={{ padding: '20px', border: '1px solid var(--line)', background: 'var(--bg-1)' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
              <span style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', letterSpacing: '0.05em' }}>
                TOTAL VOLUME
              </span>
              <div style={{ width: '32px', height: '32px', borderRadius: '8px', background: 'rgba(245, 165, 36, 0.1)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                <DollarSign size={16} color="var(--accent)" />
              </div>
            </div>
            <div style={{ fontSize: '32px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '8px' }}>
              ${stats.totalVolume.value}M
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: 'var(--good)' }}>
              <TrendingUp size={14} />
              <span>+{stats.totalVolume.change}% growth</span>
            </div>
          </div>
        </div>
      </div>

      {/* Main Content */}
      <div style={{ flex: 1, overflow: 'auto', padding: '32px' }} className="custom-scrollbar">
        <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: '24px', marginBottom: '24px' }}>
          {/* Weekly Trend Chart */}
          <div className="panel" style={{ border: '1px solid var(--line)', background: 'var(--bg-1)' }}>
            <div style={{ padding: '20px 24px', borderBottom: '1px solid var(--line)' }}>
              <h3 style={{ fontSize: '15px', fontWeight: '600', color: 'var(--ink-0)' }}>
                Case Activity Trend
              </h3>
              <p style={{ fontSize: '12px', color: 'var(--ink-3)', marginTop: '4px' }}>
                Daily case volume over the past week
              </p>
            </div>
            <div style={{ padding: '32px 24px' }}>
              <div style={{ display: 'flex', alignItems: 'flex-end', gap: '12px', height: '240px' }}>
                {weeklyTrend.map((day, i) => {
                  const heightPercent = (day.cases / maxCases) * 100;
                  return (
                    <div key={i} style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '12px', height: '100%' }}>
                      <div style={{ flex: 1, display: 'flex', alignItems: 'flex-end', position: 'relative' }}>
                        <div
                          style={{
                            width: '100%',
                            height: `${heightPercent}%`,
                            background: 'linear-gradient(180deg, var(--accent) 0%, rgba(245, 165, 36, 0.6) 100%)',
                            borderRadius: '6px 6px 0 0',
                            position: 'relative',
                            transition: 'all 0.3s ease',
                            cursor: 'pointer',
                          }}
                          onMouseEnter={(e) => {
                            e.currentTarget.style.filter = 'brightness(1.2)';
                          }}
                          onMouseLeave={(e) => {
                            e.currentTarget.style.filter = 'brightness(1)';
                          }}
                        >
                          <div style={{
                            position: 'absolute',
                            top: '-24px',
                            left: '50%',
                            transform: 'translateX(-50%)',
                            fontSize: '11px',
                            fontWeight: '600',
                            color: 'var(--ink-0)',
                          }}>
                            {day.cases}
                          </div>
                        </div>
                      </div>
                      <div style={{
                        textAlign: 'center',
                        fontSize: '11px',
                        fontWeight: '500',
                        color: 'var(--ink-3)',
                        paddingTop: '8px',
                        borderTop: '1px solid var(--line)',
                      }}>
                        {day.day}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>

          {/* Blockchain Distribution */}
          <div className="panel" style={{ border: '1px solid var(--line)', background: 'var(--bg-1)' }}>
            <div style={{ padding: '20px 24px', borderBottom: '1px solid var(--line)' }}>
              <h3 style={{ fontSize: '15px', fontWeight: '600', color: 'var(--ink-0)' }}>
                Blockchain Distribution
              </h3>
              <p style={{ fontSize: '12px', color: 'var(--ink-3)', marginTop: '4px' }}>
                Cases by network
              </p>
            </div>
            <div style={{ padding: '24px' }}>
              {casesByChain.map((item, i) => (
                <div key={i} style={{ marginBottom: i < casesByChain.length - 1 ? '24px' : 0 }}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <div style={{
                        width: '8px',
                        height: '8px',
                        borderRadius: '2px',
                        background: item.color,
                      }} />
                      <span style={{ fontSize: '13px', fontWeight: '500', color: 'var(--ink-0)' }}>
                        {item.chain}
                      </span>
                    </div>
                    <span style={{ fontSize: '13px', fontWeight: '600', color: 'var(--ink-0)' }} className="mono">
                      {item.count}
                    </span>
                  </div>
                  <div style={{ height: '6px', background: 'var(--bg-3)', borderRadius: '3px', overflow: 'hidden' }}>
                    <div style={{
                      width: `${item.percentage}%`,
                      height: '100%',
                      background: item.color,
                      transition: 'width 0.3s ease',
                    }} />
                  </div>
                  <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginTop: '4px' }}>
                    {item.percentage}% of total
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Top VASPs Table */}
        <div className="panel" style={{ border: '1px solid var(--line)', background: 'var(--bg-1)' }}>
          <div style={{ padding: '20px 24px', borderBottom: '1px solid var(--line)' }}>
            <h3 style={{ fontSize: '15px', fontWeight: '600', color: 'var(--ink-0)' }}>
              Top VASPs by Activity
            </h3>
            <p style={{ fontSize: '12px', color: 'var(--ink-3)', marginTop: '4px' }}>
              Most frequently involved service providers
            </p>
          </div>
          <div style={{ overflow: 'hidden' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ background: 'var(--bg-2)', borderBottom: '1px solid var(--line)' }}>
                  <th style={{ padding: '12px 24px', textAlign: 'left', fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', letterSpacing: '0.05em' }}>VASP</th>
                  <th style={{ padding: '12px 24px', textAlign: 'right', fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', letterSpacing: '0.05em' }}>CASES</th>
                  <th style={{ padding: '12px 24px', textAlign: 'right', fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', letterSpacing: '0.05em' }}>VOLUME</th>
                  <th style={{ padding: '12px 24px', textAlign: 'right', fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', letterSpacing: '0.05em' }}>RISK</th>
                  <th style={{ padding: '12px 24px', textAlign: 'right', fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', letterSpacing: '0.05em' }}>TREND</th>
                </tr>
              </thead>
              <tbody>
                {topVASPs.map((vasp, i) => (
                  <tr key={i} style={{
                    borderBottom: i < topVASPs.length - 1 ? '1px solid var(--line)' : 'none',
                    cursor: 'pointer',
                    transition: 'background 0.15s',
                  }}
                  onMouseEnter={(e) => e.currentTarget.style.background = 'var(--bg-2)'}
                  onMouseLeave={(e) => e.currentTarget.style.background = 'transparent'}
                  >
                    <td style={{ padding: '16px 24px' }}>
                      <span style={{ fontSize: '13px', fontWeight: '500', color: 'var(--ink-0)' }}>
                        {vasp.name}
                      </span>
                    </td>
                    <td style={{ padding: '16px 24px', textAlign: 'right' }}>
                      <span className="mono" style={{ fontSize: '13px', color: 'var(--ink-1)' }}>
                        {vasp.cases}
                      </span>
                    </td>
                    <td style={{ padding: '16px 24px', textAlign: 'right' }}>
                      <span className="mono" style={{ fontSize: '13px', color: 'var(--ink-1)' }}>
                        ${vasp.volume.toFixed(1)}K
                      </span>
                    </td>
                    <td style={{ padding: '16px 24px', textAlign: 'right' }}>
                      <span style={{
                        fontSize: '13px',
                        fontWeight: '600',
                        color: vasp.risk >= 80 ? 'var(--crit)' : vasp.risk >= 60 ? 'var(--warn)' : 'var(--good)',
                      }}>
                        {vasp.risk}
                      </span>
                    </td>
                    <td style={{ padding: '16px 24px', textAlign: 'right' }}>
                      <span style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: '4px',
                        fontSize: '12px',
                        color: vasp.change > 0 ? 'var(--good)' : vasp.change < 0 ? 'var(--crit)' : 'var(--ink-3)',
                      }}>
                        {vasp.change > 0 ? <TrendingUp size={12} /> : vasp.change < 0 ? <TrendingDown size={12} /> : null}
                        {vasp.change > 0 ? '+' : ''}{vasp.change}%
                      </span>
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
