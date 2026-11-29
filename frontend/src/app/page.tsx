'use client';

import { useState } from 'react';
import { Map, Network, Plus } from 'lucide-react';
import { useRouter } from 'next/navigation';
import LoadingScreen from '@/components/ui/LoadingScreen';
import apiClient from '@/lib/api';
import { DEFAULT_TIMEFRAME, TIMEFRAMES, type Timeframe } from '@/lib/timeframe';

type CaseRow = {
  id: string;
  wallet: string;
  vasp: string;
  risk: number;
  chain: string;
  status: string;
  analyst: string;
};

const cases: CaseRow[] = [
  {
    id: '2026-CR-0891',
    wallet: '0x74a2f3d8...c19e',
    vasp: 'Binance',
    risk: 73,
    chain: 'ETH',
    status: 'active',
    analyst: 'K. Ito · 2m',
  },
  {
    id: '2026-CR-0887',
    wallet: 'bc1qzh4k...9x2p',
    vasp: 'Garantex',
    risk: 94,
    chain: 'BTC',
    status: 'critical',
    analyst: 'M. Rossi · 8m',
  },
  {
    id: '2026-CR-0884',
    wallet: 'TQn9Y2...4mLp',
    vasp: 'Huobi',
    risk: 61,
    chain: 'TRX',
    status: 'active',
    analyst: 'A. Sharma · 14m',
  },
  {
    id: '2026-CR-0881',
    wallet: '0x9f21e6...8a4d',
    vasp: 'Tornado.cash',
    risk: 88,
    chain: 'ETH',
    status: 'critical',
    analyst: 'S. Chen · 22m',
  },
  {
    id: '2026-CR-0879',
    wallet: '0x3c8b1a...2f7c',
    vasp: 'KuCoin',
    risk: 54,
    chain: 'BSC',
    status: 'active',
    analyst: 'J. Dupont · 31m',
  },
  {
    id: '2026-CR-0876',
    wallet: 'bc1qam3...7k4v',
    vasp: 'Coinbase',
    risk: 22,
    chain: 'BTC',
    status: 'closed',
    analyst: 'K. Ito · 1h',
  },
];

const seedActivity = [
  {
    severity: 'info',
    title: 'Cluster expanded',
    detail: '+6 wallets linked to 0x74a2...c19e',
    time: '23s ago',
  },
  {
    severity: 'critical',
    title: 'Rapid movement',
    detail: '$0.61M across 7 hops in 12 min',
    time: '23s ago',
  },
  {
    severity: 'info',
    title: 'VASP heartbeat',
    detail: 'WazirX · API 200 · 99ms',
    time: '41s ago',
  },
  {
    severity: 'info',
    title: 'Attribution complete',
    detail: '0x74a2f3...c19e → Upbit (97% confidence)',
    time: '53s ago',
  },
  {
    severity: 'critical',
    title: 'High-risk transfer',
    detail: 'bc1qzh4k...9x2p · $0.88M · risk 71',
    time: '1m ago',
  },
  {
    severity: 'warning',
    title: 'Mixer interaction',
    detail: 'bc1qam3...7k4v deposited to Tornado.cash',
    time: '1m ago',
  },
];

function Sparkline({ color = 'var(--accent)' }: { color?: string }) {
  return (
    <svg className="sparkline" viewBox="0 0 60 22" fill="none">
      <path
        d="M1 15 8 14 15 16 22 12 29 14 36 10 43 12 51 8 59 9"
        stroke={color}
        strokeWidth="1"
      />
    </svg>
  );
}

function ActivityFeed({ paused, onPause }: { paused: boolean; onPause: () => void }) {
  const [items, setItems] = useState(seedActivity);

  return (
    <div className="panel activity">
      <div className="panel-header">
        <span className="panel-title">
          <i className="tick">◆</i> Live activity <i className="status-live">●</i>
        </span>
        <button className="mini-button" onClick={onPause}>
          {paused ? 'Resume' : 'Pause'}
        </button>
      </div>
      <div className="activity-list custom-scrollbar">
        {items.map((item, i) => (
          <div className="activity-item" key={`${item.title}-${i}`}>
            <i
              className={`severity ${
                item.severity === 'critical'
                  ? 'critical'
                  : item.severity === 'warning'
                  ? 'warning'
                  : ''
              }`}
            />
            <div>
              <div className="activity-message">{item.title}</div>
              <div className="activity-detail mono">{item.detail}</div>
              <small style={{ color: 'var(--ink-3)' }}>{item.time}</small>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function Dashboard() {
  const router = useRouter();
  const [wallet, setWallet] = useState('');
  const [timeframe, setTimeframe] = useState<Timeframe>(DEFAULT_TIMEFRAME);
  const [loading, setLoading] = useState(false);
  const [paused, setPaused] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function analyze() {
    if (!wallet.trim() || loading) return;
    setLoading(true);
    setError(null);
    try {
      const result = await apiClient.analyzeWallet({ wallet_address: wallet.trim(), chain: 'ethereum' });
      if (result?.analysis_id) {
        // Carry the chosen timeframe into the analysis page via the URL so the
        // graph loads with the same window the user picked here.
        router.push(`/analysis/${result.analysis_id}?timeframe=${timeframe}`);
        return;
      }
      setError('The analysis service did not return an analysis ID.');
      setLoading(false);
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data
        ?.detail;
      setError(
        detail
          ? `Analysis request rejected: ${detail}`
          : 'Could not reach the analysis service at localhost:8000. The backend appears to be offline or unreachable.'
      );
      setLoading(false);
    }
  }

  return (
    <>
      <main className="workspace">
        <section className="column left-column custom-scrollbar">
          <div className="panel">
            <div className="panel-header">
              <span className="panel-title">
                <i className="tick">◆</i> Overview
              </span>
              <div>
                <button className="mini-button active">24H</button>{' '}
                <button className="mini-button">7D</button>{' '}
                <button className="mini-button">30D</button>
              </div>
            </div>
            <div className="metric-grid">
              {[
                ['Active cases', '127', '+12%', ''],
                ['Critical alerts', '23', '+4', 'crit'],
                ['Attribution rate', '87.3%', '+2.1pt', 'good'],
                ['Wallets under watch', '4.2K', '+184', ''],
              ].map(([label, value, delta, tone]) => (
                <div className="metric" key={label}>
                  <span className="metric-label">{label}</span>
                  <Sparkline
                    color={
                      tone === 'crit'
                        ? 'var(--crit)'
                        : tone === 'good'
                        ? 'var(--good)'
                        : undefined
                    }
                  />
                  <div className={`metric-value ${tone}`}>{value}</div>
                  <div className="metric-delta">
                    ▲ {delta} <span style={{ color: 'var(--ink-3)' }}>vs 30d</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
          <div className="panel" style={{ flex: 1 }}>
            <div className="panel-header">
              <span className="panel-title">
                <i className="tick">◆</i> Investigations (10)
              </span>
              <div>
                <button className="mini-button">Filter</button>{' '}
                <button className="mini-button" onClick={() => router.push('/cases')}>
                  <Plus size={11} /> New
                </button>
              </div>
            </div>
            <div className="panel-body custom-scrollbar">
              <table className="cases-table">
                <thead>
                  <tr>
                    <th>Risk</th>
                    <th>Case</th>
                    <th>Wallet</th>
                    <th>Chain</th>
                  </tr>
                </thead>
                <tbody>
                  {cases.map(item => (
                    <tr key={item.id} onClick={() => router.push(`/analysis/${item.id}`)}>
                      <td
                        className={
                          item.risk >= 80 ? 'risk-critical' : item.risk < 40 ? 'risk-good' : ''
                        }
                      >
                        <span className="risk-bar">
                          <i
                            style={{
                              width: `${item.risk}%`,
                              background:
                                item.risk >= 80
                                  ? 'var(--crit)'
                                  : item.risk < 40
                                  ? 'var(--good)'
                                  : 'var(--warn)',
                            }}
                          />
                        </span>
                        {item.risk}
                      </td>
                      <td>
                        <b className="mono">{item.id.replace('2026-', '')}</b>
                        <small style={{ display: 'block', color: 'var(--ink-3)' }}>
                          {item.analyst}
                        </small>
                      </td>
                      <td>
                        <span className="mono">{item.wallet}</span>
                        <small style={{ display: 'block', color: 'var(--ink-3)' }}>
                          {item.vasp}
                        </small>
                      </td>
                      <td>
                        <span className="chain">{item.chain}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </section>
        <section className="column center-column">
          <div className="panel" style={{ height: '100%' }}>
            <div className="panel-header">
              <span className="panel-title">
                <i className="tick">◆</i> Wallet network{' '}
                <span
                  className="mono"
                  style={{ color: 'var(--ink-3)', textTransform: 'none', letterSpacing: 0 }}
                >
                  0x74a2...c19e
                </span>
              </span>
              <div>
                <button className="mini-button active">Force</button>{' '}
                <button className="mini-button">Radial</button>{' '}
                <button className="mini-button">Labels</button>
              </div>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
              <div
                style={{
                  flex: 1,
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  justifyContent: 'center',
                  padding: '20px',
                }}
              >
                <Network
                  size={44}
                  strokeWidth={1.2}
                  color="var(--accent)"
                  style={{ marginBottom: 18, opacity: 0.9 }}
                />
                <div style={{ textAlign: 'center', maxWidth: 420, marginBottom: 24 }}>
                  <strong
                    style={{
                      display: 'block',
                      fontSize: 16,
                      marginBottom: 6,
                      color: 'var(--ink-0)',
                    }}
                  >
                    Select an investigation
                  </strong>
                  <span style={{ color: 'var(--ink-2)', fontSize: 12 }}>
                    Analyze a wallet to open its network
                  </span>
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10, width: '100%', maxWidth: 520 }}>
                  <div style={{ display: 'flex', gap: 10, width: '100%' }}>
                    <input
                      value={wallet}
                      onChange={event => setWallet(event.target.value)}
                      onKeyDown={event => event.key === 'Enter' && analyze()}
                      placeholder="0x... Ethereum mainnet wallet address"
                      style={{
                        flex: 1,
                        height: 38,
                        padding: '0 14px',
                        background: 'var(--bg-2)',
                        border: '1px solid var(--line-strong)',
                        borderRadius: 5,
                        color: 'var(--ink-0)',
                        fontSize: 13,
                        outline: 'none',
                        transition: 'border-color 0.15s',
                      }}
                      onFocus={e => (e.target.style.borderColor = 'var(--accent)')}
                      onBlur={e => (e.target.style.borderColor = 'var(--line-strong)')}
                    />
                    <button
                      className="btn-primary"
                      onClick={analyze}
                      style={{ height: 38, padding: '0 20px', whiteSpace: 'nowrap' }}
                    >
                      Find network
                    </button>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <span
                      className="mono"
                      style={{ fontSize: 10, color: 'var(--ink-3)', letterSpacing: '.1em', textTransform: 'uppercase' }}
                    >
                      Timeframe
                    </span>
                    <div
                      role="group"
                      aria-label="Timeframe"
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 2,
                        padding: 2,
                        border: '1px solid var(--line-strong)',
                        borderRadius: 4,
                        background: 'var(--bg-2)',
                      }}
                    >
                      {TIMEFRAMES.map(tf => (
                        <button
                          key={tf.key}
                          type="button"
                          onClick={() => setTimeframe(tf.key)}
                          className={`mini-button ${timeframe === tf.key ? 'active' : ''}`}
                          title={tf.key === 'all' ? 'All transactions' : `Last ${tf.label}`}
                          style={{ height: 22, padding: '0 8px', fontSize: 10 }}
                        >
                          {tf.label}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
              <div
                style={{
                  borderTop: '1px solid var(--line)',
                  padding: '16px 20px',
                  background: 'var(--bg-2)',
                }}
              >
                <div
                  className="mono"
                  style={{
                    fontSize: 10,
                    color: 'var(--ink-3)',
                    marginBottom: 10,
                    letterSpacing: '.1em',
                  }}
                >
                  QUICK START
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
                  {[
                    ['0x5227f603c1ee34ce3c06efe6477003bdfccb2f8c', 'Binance Exploiter 2 (High Risk)'],
                    ['0x098b716b8aaf21512996dc57eb0615e2383e2f96', 'Lazarus Group · Ronin (OFAC)'],
                    ['0x28C6c06298d514Db089934071355E5743bf21d60', 'Binance 14 Hot Wallet (VASP)'],
                    ['0x71660c4005BA85c37ccec55d0C4493E66Fe775d3', 'Coinbase Hot Wallet (VASP)'],
                  ].map(([addr, label]) => (
                    <button
                      key={addr}
                      onClick={() => {
                        setWallet(addr);
                      }}
                      style={{
                        display: 'flex',
                        flexDirection: 'column',
                        alignItems: 'flex-start',
                        padding: '10px 12px',
                        background: 'var(--bg-1)',
                        border: '1px solid var(--line-strong)',
                        borderRadius: 5,
                        textAlign: 'left',
                        transition: 'all 0.15s',
                      }}
                      onMouseEnter={e => {
                        e.currentTarget.style.borderColor = 'var(--accent)';
                        e.currentTarget.style.background = 'var(--bg-3)';
                      }}
                      onMouseLeave={e => {
                        e.currentTarget.style.borderColor = 'var(--line-strong)';
                        e.currentTarget.style.background = 'var(--bg-1)';
                      }}
                    >
                      <span
                        className="mono"
                        style={{
                          fontSize: 10,
                          color: 'var(--ink-1)',
                          marginBottom: 4,
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                          width: '100%',
                        }}
                      >
                        {addr.slice(0, 10)}...{addr.slice(-6)}
                      </span>
                      <span style={{ fontSize: 11, color: 'var(--ink-2)' }}>{label}</span>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </section>
        <section className="column right-column">
          <ActivityFeed paused={paused} onPause={() => setPaused(value => !value)} />
          <div className="panel" style={{ flex: '0 0 245px' }}>
            <div className="panel-header">
              <span className="panel-title">
                <i className="tick">◆</i> VASP exposure
              </span>
              <button className="mini-button active">Risk</button>
            </div>
            <div className="empty-state">
              <Map size={80} strokeWidth={0.7} color="var(--line-strong)" />
              <span>18 tracked providers</span>
            </div>
          </div>
        </section>
      </main>
      {(loading || error) && (
        <LoadingScreen
          error={error}
          onRetry={error ? analyze : undefined}
          onDismiss={
            error
              ? () => {
                  setError(null);
                  setLoading(false);
                }
              : undefined
          }
        />
      )}
    </>
  );
}
