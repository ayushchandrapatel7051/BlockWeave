'use client';

import { useState } from 'react';

interface FilterPanelProps {
  onFilterChange?: (filters: any) => void;
}

export default function LeftPanel({ onFilterChange }: FilterPanelProps) {
  const [amountRange, setAmountRange] = useState({ min: 0, max: 100 });
  const [dateRange, setDateRange] = useState({ start: '', end: '' });
  const [riskLevels, setRiskLevels] = useState({
    critical: true,
    high: true,
    medium: true,
    low: false,
  });
  const [entityTypes, setEntityTypes] = useState({
    exchanges: true,
    mixers: true,
    sanctioned: true,
    intermediaries: true,
    unknown: true,
  });

  const handleReset = () => {
    setAmountRange({ min: 0, max: 100 });
    setDateRange({ start: '', end: '' });
    setRiskLevels({ critical: true, high: true, medium: true, low: false });
    setEntityTypes({ exchanges: true, mixers: true, sanctioned: true, intermediaries: true, unknown: true });
  };

  return (
    <div className="w-80 h-full bg-bg-secondary border-r border-slate-700 overflow-y-auto custom-scrollbar">
      <div className="p-4">
        <h2 className="text-xl font-bold mb-4 text-accent-primary">FILTERS & LAYERS</h2>

        {/* Transaction Filters */}
        <div className="mb-6">
          <h3 className="text-sm font-semibold mb-3 text-text-primary flex items-center">
            🎛️ TRANSACTION FILTERS
          </h3>

          {/* Amount Range */}
          <div className="glass-card p-3 mb-3">
            <label className="text-xs text-text-secondary mb-2 block">Amount Range</label>
            <div className="flex items-center gap-2 mb-2">
              <input
                type="number"
                value={amountRange.min}
                onChange={(e) => setAmountRange({ ...amountRange, min: Number(e.target.value) })}
                className="input-primary text-xs py-1 w-20"
                placeholder="Min"
              />
              <span className="text-text-secondary">to</span>
              <input
                type="number"
                value={amountRange.max}
                onChange={(e) => setAmountRange({ ...amountRange, max: Number(e.target.value) })}
                className="input-primary text-xs py-1 w-20"
                placeholder="Max"
              />
            </div>
            <input
              type="range"
              min="0"
              max="100"
              value={amountRange.max}
              onChange={(e) => setAmountRange({ ...amountRange, max: Number(e.target.value) })}
              className="w-full"
            />
          </div>

          {/* Date Range */}
          <div className="glass-card p-3 mb-3">
            <label className="text-xs text-text-secondary mb-2 block">Date Range</label>
            <div className="flex flex-col gap-2">
              <input
                type="date"
                value={dateRange.start}
                onChange={(e) => setDateRange({ ...dateRange, start: e.target.value })}
                className="input-primary text-xs py-1"
              />
              <input
                type="date"
                value={dateRange.end}
                onChange={(e) => setDateRange({ ...dateRange, end: e.target.value })}
                className="input-primary text-xs py-1"
              />
            </div>
            <div className="flex gap-1 mt-2">
              <button className="text-xs px-2 py-1 bg-bg-tertiary rounded hover:bg-bg-hover transition-colors">
                24h
              </button>
              <button className="text-xs px-2 py-1 bg-bg-tertiary rounded hover:bg-bg-hover transition-colors">
                7d
              </button>
              <button className="text-xs px-2 py-1 bg-bg-tertiary rounded hover:bg-bg-hover transition-colors">
                30d
              </button>
              <button className="text-xs px-2 py-1 bg-bg-tertiary rounded hover:bg-bg-hover transition-colors">
                All
              </button>
            </div>
          </div>
        </div>

        {/* Risk Level Filters */}
        <div className="mb-6">
          <h3 className="text-sm font-semibold mb-3 text-text-primary flex items-center">
            🔍 RISK LEVEL
          </h3>
          <div className="glass-card p-3">
            <label className="flex items-center gap-2 mb-2 cursor-pointer hover:bg-bg-hover p-2 rounded transition-colors">
              <input
                type="checkbox"
                checked={riskLevels.critical}
                onChange={(e) => setRiskLevels({ ...riskLevels, critical: e.target.checked })}
                className="w-4 h-4"
              />
              <span className="text-sm text-accent-danger">Critical (80-100)</span>
            </label>
            <label className="flex items-center gap-2 mb-2 cursor-pointer hover:bg-bg-hover p-2 rounded transition-colors">
              <input
                type="checkbox"
                checked={riskLevels.high}
                onChange={(e) => setRiskLevels({ ...riskLevels, high: e.target.checked })}
                className="w-4 h-4"
              />
              <span className="text-sm text-accent-warning">High (60-79)</span>
            </label>
            <label className="flex items-center gap-2 mb-2 cursor-pointer hover:bg-bg-hover p-2 rounded transition-colors">
              <input
                type="checkbox"
                checked={riskLevels.medium}
                onChange={(e) => setRiskLevels({ ...riskLevels, medium: e.target.checked })}
                className="w-4 h-4"
              />
              <span className="text-sm text-accent-info">Medium (40-59)</span>
            </label>
            <label className="flex items-center gap-2 cursor-pointer hover:bg-bg-hover p-2 rounded transition-colors">
              <input
                type="checkbox"
                checked={riskLevels.low}
                onChange={(e) => setRiskLevels({ ...riskLevels, low: e.target.checked })}
                className="w-4 h-4"
              />
              <span className="text-sm text-accent-success">Low (0-39)</span>
            </label>
          </div>
        </div>

        {/* Entity Types */}
        <div className="mb-6">
          <h3 className="text-sm font-semibold mb-3 text-text-primary flex items-center">
            🏷️ ENTITY TYPES
          </h3>
          <div className="glass-card p-3">
            <label className="flex items-center gap-2 mb-2 cursor-pointer hover:bg-bg-hover p-2 rounded transition-colors">
              <input
                type="checkbox"
                checked={entityTypes.exchanges}
                onChange={(e) => setEntityTypes({ ...entityTypes, exchanges: e.target.checked })}
                className="w-4 h-4"
              />
              <span className="text-sm">🏦 Exchanges (123)</span>
            </label>
            <label className="flex items-center gap-2 mb-2 cursor-pointer hover:bg-bg-hover p-2 rounded transition-colors">
              <input
                type="checkbox"
                checked={entityTypes.mixers}
                onChange={(e) => setEntityTypes({ ...entityTypes, mixers: e.target.checked })}
                className="w-4 h-4"
              />
              <span className="text-sm">🌀 Mixers/Tumblers (45)</span>
            </label>
            <label className="flex items-center gap-2 mb-2 cursor-pointer hover:bg-bg-hover p-2 rounded transition-colors">
              <input
                type="checkbox"
                checked={entityTypes.sanctioned}
                onChange={(e) => setEntityTypes({ ...entityTypes, sanctioned: e.target.checked })}
                className="w-4 h-4"
              />
              <span className="text-sm">⚠️ Sanctioned (12)</span>
            </label>
            <label className="flex items-center gap-2 mb-2 cursor-pointer hover:bg-bg-hover p-2 rounded transition-colors">
              <input
                type="checkbox"
                checked={entityTypes.intermediaries}
                onChange={(e) => setEntityTypes({ ...entityTypes, intermediaries: e.target.checked })}
                className="w-4 h-4"
              />
              <span className="text-sm">📍 Intermediaries (567)</span>
            </label>
            <label className="flex items-center gap-2 cursor-pointer hover:bg-bg-hover p-2 rounded transition-colors">
              <input
                type="checkbox"
                checked={entityTypes.unknown}
                onChange={(e) => setEntityTypes({ ...entityTypes, unknown: e.target.checked })}
                className="w-4 h-4"
              />
              <span className="text-sm">❓ Unknown (234)</span>
            </label>
          </div>
        </div>

        {/* Layers */}
        <div className="mb-6">
          <h3 className="text-sm font-semibold mb-3 text-text-primary flex items-center">
            🗺️ LAYERS
          </h3>
          <div className="glass-card p-3">
            <label className="flex items-center gap-2 mb-2 cursor-pointer hover:bg-bg-hover p-2 rounded transition-colors">
              <input type="checkbox" defaultChecked className="w-4 h-4" />
              <span className="text-sm">Transaction Flows</span>
            </label>
            <label className="flex items-center gap-2 mb-2 cursor-pointer hover:bg-bg-hover p-2 rounded transition-colors">
              <input type="checkbox" defaultChecked className="w-4 h-4" />
              <span className="text-sm">Risk Heatmap</span>
            </label>
            <label className="flex items-center gap-2 mb-2 cursor-pointer hover:bg-bg-hover p-2 rounded transition-colors">
              <input type="checkbox" defaultChecked className="w-4 h-4" />
              <span className="text-sm">VASP Clusters</span>
            </label>
            <label className="flex items-center gap-2 mb-2 cursor-pointer hover:bg-bg-hover p-2 rounded transition-colors">
              <input type="checkbox" className="w-4 h-4" />
              <span className="text-sm">Cross-chain Bridges</span>
            </label>
            <label className="flex items-center gap-2 cursor-pointer hover:bg-bg-hover p-2 rounded transition-colors">
              <input type="checkbox" className="w-4 h-4" />
              <span className="text-sm">Geographic Data</span>
            </label>
          </div>
        </div>

        {/* Actions */}
        <div className="flex gap-2">
          <button
            onClick={handleReset}
            className="flex-1 btn-secondary text-sm"
          >
            🔄 Reset
          </button>
          <button className="flex-1 btn-primary text-sm">
            📥 Save View
          </button>
        </div>
      </div>
    </div>
  );
}
