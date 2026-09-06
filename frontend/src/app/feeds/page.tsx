'use client';

import { useEffect, useState } from 'react';
import { Activity, Pause, Play, TrendingUp, ArrowRight, AlertCircle, ArrowUpRight, ArrowDownRight, AlertTriangle } from 'lucide-react';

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

export default function FeedsPage() {
  const [isPaused, setIsPaused] = useState(false);
  const [feeds, setFeeds] = useState<FeedItem[]>([]);
  const [filter, setFilter] = useState<'all' | 'high-risk' | 'mixer'>('all');

  // Generate initial feed data
  useEffect(() => {
    const generateFeed = (): FeedItem => ({
      id: Date.now().toString() + Math.random(),
      timestamp: new Date(),
      type: ['transfer', 'deposit', 'withdrawal', 'mixer', 'alert'][Math.floor(Math.random() * 5)] as any,
      from: `0x${Math.random().toString(16).slice(2, 10)}...${Math.random().toString(16).slice(2, 6)}`,
      to: `0x${Math.random().toString(16).slice(2, 10)}...${Math.random().toString(16).slice(2, 6)}`,
      amount: Math.random() * 10,
      currency: ['ETH', 'BTC', 'USDT'][Math.floor(Math.random() * 3)],
      risk: Math.floor(Math.random() * 100),
      chain: ['ETH', 'BTC', 'TRX'][Math.floor(Math.random() * 3)],
    });

    setFeeds(Array.from({ length: 10 }, generateFeed));
  }, []);

  // Auto-refresh feed
  useEffect(() => {
    if (isPaused) return;

    const interval = setInterval(() => {
      const newFeed: FeedItem = {
        id: Date.now().toString() + Math.random(),
        timestamp: new Date(),
        type: ['transfer', 'deposit', 'withdrawal', 'mixer', 'alert'][Math.floor(Math.random() * 5)] as any,
        from: `0x${Math.random().toString(16).slice(2, 10)}...${Math.random().toString(16).slice(2, 6)}`,
        to: `0x${Math.random().toString(16).slice(2, 10)}...${Math.random().toString(16).slice(2, 6)}`,
        amount: Math.random() * 10,
        currency: ['ETH', 'BTC', 'USDT'][Math.floor(Math.random() * 3)],
        risk: Math.floor(Math.random() * 100),
        chain: ['ETH', 'BTC', 'TRX'][Math.floor(Math.random() * 3)],
      };

      setFeeds(prev => [newFeed, ...prev].slice(0, 50));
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

  return (
    <main className="workspace" style={{ gridColumn: '2', gridRow: '2', display: 'flex', flexDirection: 'column' }}>
      {/* Header */}
      <div style={{ padding: '24px 32px', borderBottom: '1px solid var(--line)' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '24px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <h1 style={{ fontSize: '28px', fontWeight: '600', color: 'var(--ink-0)' }}>
              Live Transaction Feed
            </h1>
            {!isPaused && (
              <span style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: '6px',
                padding: '4px 10px',
                background: 'rgba(87, 199, 138, 0.15)',
                border: '1px solid rgba(87, 199, 138, 0.3)',
                borderRadius: '12px',
                fontSize: '11px',
                fontWeight: '600',
                color: 'var(--good)',
              }}>
                <span style={{ width: '6px', height: '6px', borderRadius: '50%', background: 'var(--good)', animation: 'pulse 2s ease-in-out infinite' }} />
                LIVE
              </span>
            )}
          </div>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button
              className={`mini-button ${filter === 'all' ? 'active' : ''}`}
              onClick={() => setFilter('all')}
            >
              All ({stats.total})
            </button>
            <button
              className={`mini-button ${filter === 'high-risk' ? 'active' : ''}`}
              onClick={() => setFilter('high-risk')}
            >
              High Risk ({stats.highRisk})
            </button>
            <button
              className={`mini-button ${filter === 'mixer' ? 'active' : ''}`}
              onClick={() => setFilter('mixer')}
            >
              Mixers ({stats.mixers})
            </button>
            <button
              className="mini-button"
              onClick={() => setIsPaused(!isPaused)}
              style={{ minWidth: '90px' }}
            >
              {isPaused ? <Play size={12} /> : <Pause size={12} />}
              {isPaused ? 'Resume' : 'Pause'}
            </button>
          </div>
        </div>

        {/* Stats Bar */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '16px' }}>
          <div style={{
            padding: '16px',
            background: 'var(--bg-2)',
            border: '1px solid var(--line)',
            borderRadius: '8px',
          }}>
            <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '6px', letterSpacing: '0.05em' }}>
              TOTAL TRANSACTIONS
            </div>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: '8px' }}>
              <span style={{ fontSize: '24px', fontWeight: '600', color: 'var(--ink-0)' }}>
                {stats.total}
              </span>
              <span style={{ fontSize: '12px', color: 'var(--good)', display: 'flex', alignItems: 'center', gap: '2px' }}>
                <TrendingUp size={12} />
                +14
              </span>
            </div>
          </div>

          <div style={{
            padding: '16px',
            background: 'var(--bg-2)',
            border: '1px solid var(--line)',
            borderRadius: '8px',
          }}>
            <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '6px', letterSpacing: '0.05em' }}>
              HIGH RISK
            </div>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: '8px' }}>
              <span style={{ fontSize: '24px', fontWeight: '600', color: 'var(--crit)' }}>
                {stats.highRisk}
              </span>
              <span style={{ fontSize: '11px', color: 'var(--ink-3)' }}>
                {((stats.highRisk / stats.total) * 100).toFixed(0)}%
              </span>
            </div>
          </div>

          <div style={{
            padding: '16px',
            background: 'var(--bg-2)',
            border: '1px solid var(--line)',
            borderRadius: '8px',
          }}>
            <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '6px', letterSpacing: '0.05em' }}>
              MIXER ACTIVITY
            </div>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: '8px' }}>
              <span style={{ fontSize: '24px', fontWeight: '600', color: 'var(--warn)' }}>
                {stats.mixers}
              </span>
              <span style={{ fontSize: '11px', color: 'var(--ink-3)' }}>
                detected
              </span>
            </div>
          </div>

          <div style={{
            padding: '16px',
            background: 'var(--bg-2)',
            border: '1px solid var(--line)',
            borderRadius: '8px',
          }}>
            <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '6px', letterSpacing: '0.05em' }}>
              AVG RISK SCORE
            </div>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: '8px' }}>
              <span style={{ fontSize: '24px', fontWeight: '600', color: 'var(--ink-0)' }}>
                {feeds.length > 0 ? Math.round(feeds.reduce((acc, f) => acc + f.risk, 0) / feeds.length) : 0}
              </span>
              <span style={{ fontSize: '11px', color: 'var(--ink-3)' }}>
                /100
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Feed List */}
      <div style={{ flex: 1, overflow: 'auto', padding: '24px 32px' }} className="custom-scrollbar">
        <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
          {filteredFeeds.map(feed => (
            <div
              key={feed.id}
              style={{
                padding: '16px 20px',
                background: 'var(--bg-1)',
                border: `1px solid ${feed.risk >= 80 ? 'rgba(239, 76, 76, 0.3)' : 'var(--line)'}`,
                borderRadius: '8px',
                transition: 'all 0.15s',
                cursor: 'pointer',
                animation: 'slideIn 0.3s ease-out',
              }}
              onMouseEnter={(e) => {
                e.currentTarget.style.background = 'var(--bg-2)';
                e.currentTarget.style.borderColor = 'var(--accent)';
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.background = 'var(--bg-1)';
                e.currentTarget.style.borderColor = feed.risk >= 80 ? 'rgba(239, 76, 76, 0.3)' : 'var(--line)';
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
                {/* Icon */}
                <div style={{
                  width: '40px',
                  height: '40px',
                  borderRadius: '8px',
                  background: feed.risk >= 80 ? 'rgba(239, 76, 76, 0.15)' : feed.risk >= 60 ? 'rgba(245, 165, 36, 0.15)' : 'rgba(87, 199, 138, 0.15)',
                  border: `1px solid ${feed.risk >= 80 ? 'rgba(239, 76, 76, 0.3)' : feed.risk >= 60 ? 'rgba(245, 165, 36, 0.3)' : 'rgba(87, 199, 138, 0.3)'}`,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  color: feed.risk >= 80 ? 'var(--crit)' : feed.risk >= 60 ? 'var(--warn)' : 'var(--good)',
                  flexShrink: 0,
                }}>
                  {getTypeIcon(feed.type)}
                </div>

                {/* Details */}
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
                    <span style={{
                      fontSize: '11px',
                      fontWeight: '600',
                      color: 'var(--ink-0)',
                      textTransform: 'uppercase',
                      letterSpacing: '0.05em',
                    }}>
                      {feed.type}
                    </span>
                    <span className="chain" style={{ fontSize: '10px' }}>
                      {feed.chain}
                    </span>
                    <span style={{ fontSize: '11px', color: 'var(--ink-3)' }}>
                      {formatTimestamp(feed.timestamp)} ago
                    </span>
                  </div>

                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px' }}>
                    <span className="mono" style={{ color: 'var(--ink-1)' }}>
                      {feed.from}
                    </span>
                    <ArrowRight size={14} color="var(--ink-3)" />
                    <span className="mono" style={{ color: 'var(--ink-1)' }}>
                      {feed.to}
                    </span>
                  </div>
                </div>

                {/* Amount */}
                <div style={{ textAlign: 'right', minWidth: '120px' }}>
                  <div className="mono" style={{
                    fontSize: '15px',
                    fontWeight: '600',
                    color: 'var(--ink-0)',
                    marginBottom: '2px',
                  }}>
                    {feed.amount.toFixed(4)} {feed.currency}
                  </div>
                  <div style={{ fontSize: '11px', color: 'var(--ink-3)' }}>
                    ≈ ${(feed.amount * (feed.currency === 'BTC' ? 40000 : feed.currency === 'ETH' ? 2500 : 1)).toFixed(2)}
                  </div>
                </div>

                {/* Risk Score */}
                <div style={{
                  width: '60px',
                  height: '60px',
                  borderRadius: '8px',
                  background: feed.risk >= 80 ? 'rgba(239, 76, 76, 0.15)' : feed.risk >= 60 ? 'rgba(245, 165, 36, 0.15)' : 'rgba(87, 199, 138, 0.15)',
                  border: `2px solid ${feed.risk >= 80 ? 'var(--crit)' : feed.risk >= 60 ? 'var(--warn)' : 'var(--good)'}`,
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  justifyContent: 'center',
                  flexShrink: 0,
                }}>
                  <span style={{
                    fontSize: '20px',
                    fontWeight: '700',
                    color: feed.risk >= 80 ? 'var(--crit)' : feed.risk >= 60 ? 'var(--warn)' : 'var(--good)',
                  }}>
                    {feed.risk}
                  </span>
                  <span style={{ fontSize: '9px', color: 'var(--ink-3)', fontWeight: '600' }}>
                    RISK
                  </span>
                </div>
              </div>
            </div>
          ))}
        </div>

        {filteredFeeds.length === 0 && (
          <div style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            height: '300px',
            color: 'var(--ink-3)',
          }}>
            <Activity size={48} style={{ marginBottom: '16px', opacity: 0.5 }} />
            <div style={{ fontSize: '15px', fontWeight: '500', marginBottom: '8px' }}>
              No transactions to display
            </div>
            <div style={{ fontSize: '13px' }}>
              Waiting for activity...
            </div>
          </div>
        )}
      </div>

      <style>{`
        @keyframes pulse {
          0%, 100% { opacity: 1; }
          50% { opacity: 0.5; }
        }
        @keyframes slideIn {
          from {
            opacity: 0;
            transform: translateX(-10px);
          }
          to {
            opacity: 1;
            transform: translateX(0);
          }
        }
      `}</style>
    </main>
  );
}
