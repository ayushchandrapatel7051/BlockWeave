'use client';

import { useState } from 'react';

interface RightPanelProps {
  selectedNode?: any;
  analysisData?: any;
}

export default function RightPanel({ selectedNode, analysisData }: RightPanelProps) {
  const [activeTab, setActiveTab] = useState<'overview' | 'transactions' | 'intel'>('overview');

  // Mock data - will be replaced with real data from API
  const mockData = analysisData || {
    wallet_address: '0x742d35Cc6634C0532925a3b844Bc9e7595f',
    chain: 'ethereum',
    attribution: {
      vasp_name: 'Binance',
      vasp_type: 'exchange',
      confidence_score: 87.3,
      confidence_level: 'high',
      hops: 2,
      deposit_address: '0xBinance...',
      total_value_traced: 2.5,
    },
    risk_assessment: {
      risk_score: 73,
      risk_level: 'high',
      risk_factors: [
        { type: 'mixer_usage', score: 30, severity: 'high', description: 'Mixer usage detected' },
        { type: 'high_frequency', score: 20, severity: 'medium', description: 'High transaction frequency' },
      ],
    },
    wallet_info: {
      balance: 12.5487,
      tx_count: 247,
      first_seen: '2024-03-15',
      last_active: '2026-08-27',
    },
  };

  return (
    <div className="w-96 h-full bg-bg-secondary border-l border-slate-700 flex flex-col">
      {/* Tabs */}
      <div className="flex border-b border-slate-700">
        <button
          onClick={() => setActiveTab('overview')}
          className={`flex-1 px-4 py-3 text-sm font-semibold transition-colors ${
            activeTab === 'overview'
              ? 'bg-bg-tertiary text-accent-primary border-b-2 border-accent-primary'
              : 'text-text-secondary hover:text-text-primary'
          }`}
        >
          📊 Overview
        </button>
        <button
          onClick={() => setActiveTab('transactions')}
          className={`flex-1 px-4 py-3 text-sm font-semibold transition-colors ${
            activeTab === 'transactions'
              ? 'bg-bg-tertiary text-accent-primary border-b-2 border-accent-primary'
              : 'text-text-secondary hover:text-text-primary'
          }`}
        >
          💰 Transactions
        </button>
        <button
          onClick={() => setActiveTab('intel')}
          className={`flex-1 px-4 py-3 text-sm font-semibold transition-colors ${
            activeTab === 'intel'
              ? 'bg-bg-tertiary text-accent-primary border-b-2 border-accent-primary'
              : 'text-text-secondary hover:text-text-primary'
          }`}
        >
          🎯 Intel
        </button>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto custom-scrollbar p-4">
        {activeTab === 'overview' && (
          <div className="space-y-4">
            {/* Selected Wallet */}
            <div>
              <h3 className="text-lg font-bold mb-2 flex items-center text-accent-primary">
                <span className="mr-2">🎯</span>
                SELECTED WALLET
              </h3>
              <div className="glass-card p-3">
                <div className="font-mono text-xs break-all mb-2 text-text-primary">
                  {mockData.wallet_address}
                </div>
                <div className="flex gap-2">
                  <button className="text-xs px-2 py-1 bg-bg-tertiary rounded hover:bg-bg-hover transition-colors">
                    📋 Copy
                  </button>
                  <button className="text-xs px-2 py-1 bg-bg-tertiary rounded hover:bg-bg-hover transition-colors">
                    🔗 Explorer
                  </button>
                  <button className="text-xs px-2 py-1 bg-bg-tertiary rounded hover:bg-bg-hover transition-colors">
                    ⭐ Watch
                  </button>
                </div>
              </div>
            </div>

            {/* Attribution Result */}
            {mockData.attribution && (
              <div>
                <h3 className="text-lg font-bold mb-2 text-text-primary">ATTRIBUTION RESULT</h3>
                <div className="glass-card p-4">
                  <div className="flex items-center gap-2 mb-3">
                    <span className="text-2xl">🏦</span>
                    <div>
                      <div className="font-bold text-accent-success">
                        {mockData.attribution.vasp_name}
                      </div>
                      <div className="text-xs text-text-secondary capitalize">
                        {mockData.attribution.vasp_type}
                      </div>
                    </div>
                  </div>

                  <div className="mb-3">
                    <div className="text-xs text-text-secondary mb-1">Confidence</div>
                    <div className="flex items-center gap-2">
                      <div className="flex-1 bg-bg-primary rounded-full h-2 overflow-hidden">
                        <div
                          className="h-full bg-gradient-to-r from-accent-primary to-accent-success transition-all"
                          style={{ width: `${mockData.attribution.confidence_score}%` }}
                        ></div>
                      </div>
                      <span className="text-sm font-bold text-accent-primary">
                        {mockData.attribution.confidence_score}%
                      </span>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div>
                      <div className="text-text-secondary">Path</div>
                      <div className="font-semibold">{mockData.attribution.hops} hops</div>
                    </div>
                    <div>
                      <div className="text-text-secondary">Value Traced</div>
                      <div className="font-semibold">
                        {mockData.attribution.total_value_traced} ETH
                      </div>
                    </div>
                  </div>

                  <div className="mt-3 text-xs">
                    <div className="text-text-secondary mb-1">Deposit Address</div>
                    <div className="font-mono text-accent-primary">
                      {mockData.attribution.deposit_address}
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* Risk Assessment */}
            {mockData.risk_assessment && (
              <div>
                <h3 className="text-lg font-bold mb-2 text-text-primary">RISK ASSESSMENT</h3>
                <div className="glass-card p-4">
                  <div className="flex items-center justify-between mb-3">
                    <span className="text-sm text-text-secondary">Risk Score</span>
                    <span
                      className={`text-2xl font-bold ${
                        mockData.risk_assessment.risk_score >= 80
                          ? 'text-accent-danger'
                          : mockData.risk_assessment.risk_score >= 60
                          ? 'text-accent-warning'
                          : mockData.risk_assessment.risk_score >= 40
                          ? 'text-accent-info'
                          : 'text-accent-success'
                      }`}
                    >
                      🔴 {mockData.risk_assessment.risk_score}/100
                    </span>
                  </div>

                  <div className="mb-3">
                    <div
                      className={`inline-block px-3 py-1 rounded-full text-xs font-semibold uppercase ${
                        mockData.risk_assessment.risk_level === 'critical'
                          ? 'bg-accent-danger/20 text-accent-danger'
                          : mockData.risk_assessment.risk_level === 'high'
                          ? 'bg-accent-warning/20 text-accent-warning'
                          : mockData.risk_assessment.risk_level === 'medium'
                          ? 'bg-accent-info/20 text-accent-info'
                          : 'bg-accent-success/20 text-accent-success'
                      }`}
                    >
                      {mockData.risk_assessment.risk_level} Risk
                    </div>
                  </div>

                  <div className="text-xs">
                    <div className="text-text-secondary mb-2">Risk Factors:</div>
                    {mockData.risk_assessment.risk_factors.map((factor: any, idx: number) => (
                      <div key={idx} className="mb-2 p-2 bg-bg-tertiary rounded">
                        <div className="flex items-center justify-between mb-1">
                          <span className="font-semibold capitalize">
                            {factor.type.replace('_', ' ')}
                          </span>
                          <span className="text-accent-danger">+{factor.score}</span>
                        </div>
                        <div className="text-text-secondary">{factor.description}</div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}

            {/* Wallet Statistics */}
            <div>
              <h3 className="text-lg font-bold mb-2 text-text-primary">WALLET STATISTICS</h3>
              <div className="glass-card p-4">
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div>
                    <div className="text-text-secondary mb-1">Balance</div>
                    <div className="font-semibold">₿ {mockData.wallet_info.balance}</div>
                  </div>
                  <div>
                    <div className="text-text-secondary mb-1">TX Count</div>
                    <div className="font-semibold">{mockData.wallet_info.tx_count}</div>
                  </div>
                  <div>
                    <div className="text-text-secondary mb-1">First Seen</div>
                    <div className="font-semibold">{mockData.wallet_info.first_seen}</div>
                  </div>
                  <div>
                    <div className="text-text-secondary mb-1">Last Active</div>
                    <div className="font-semibold">{mockData.wallet_info.last_active}</div>
                  </div>
                </div>
              </div>
            </div>

            {/* Actions */}
            <div>
              <h3 className="text-lg font-bold mb-2 text-text-primary">ACTIONS</h3>
              <div className="space-y-2">
                <button className="w-full btn-danger text-sm">
                  🚨 Create Alert
                </button>
                <button className="w-full btn-primary text-sm">
                  📝 Add to Case
                </button>
                <button className="w-full btn-secondary text-sm">
                  ❄️ Request Freeze
                </button>
                <button className="w-full btn-secondary text-sm">
                  📤 Export Report
                </button>
              </div>
            </div>
          </div>
        )}

        {activeTab === 'transactions' && (
          <div>
            <h3 className="text-lg font-bold mb-3 text-accent-primary">Recent Transactions</h3>
            <div className="space-y-2">
              {[1, 2, 3, 4, 5].map((i) => (
                <div key={i} className="glass-card p-3 text-xs">
                  <div className="flex justify-between mb-1">
                    <span className="font-mono text-accent-primary">0x7a3f...</span>
                    <span className="text-accent-success">+0.5 ETH</span>
                  </div>
                  <div className="text-text-secondary">2 hours ago</div>
                </div>
              ))}
            </div>
          </div>
        )}

        {activeTab === 'intel' && (
          <div>
            <h3 className="text-lg font-bold mb-3 text-accent-primary">Intelligence Data</h3>
            <div className="glass-card p-4">
              <div className="text-sm text-text-secondary">
                No additional intelligence data available.
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
