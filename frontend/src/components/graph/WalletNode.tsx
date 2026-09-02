'use client';

import { memo } from 'react';
import { Handle, Position, NodeProps } from 'reactflow';

interface WalletNodeData {
  address: string;
  type: 'suspect' | 'vasp' | 'mixer' | 'intermediary' | 'unknown';
  balance?: number;
  risk?: number;
  label?: string;
  icon?: string;
  tags?: string[];
}

function WalletNode({ data }: NodeProps<WalletNodeData>) {
  const { address, type, balance, risk, label, icon, tags } = data;

  // Determine node styling based on type
  const getNodeStyle = () => {
    switch (type) {
      case 'suspect':
        return 'border-accent-danger bg-accent-danger/10 shadow-glow-danger';
      case 'vasp':
        return 'border-accent-success bg-accent-success/10';
      case 'mixer':
        return 'border-accent-warning bg-accent-warning/10';
      case 'intermediary':
        return 'border-node-default bg-node-default/10';
      default:
        return 'border-node-unknown bg-node-unknown/10';
    }
  };

  const getIcon = () => {
    if (icon) return icon;
    switch (type) {
      case 'suspect':
        return '🎯';
      case 'vasp':
        return '🏦';
      case 'mixer':
        return '🌀';
      case 'intermediary':
        return '📍';
      default:
        return '❓';
    }
  };

  const truncateAddress = (addr: string) => {
    if (addr.length <= 12) return addr;
    return `${addr.slice(0, 6)}...${addr.slice(-4)}`;
  };

  return (
    <div
      className={`
        relative px-4 py-3 rounded-lg border-2 min-w-[140px]
        ${getNodeStyle()}
        backdrop-blur-sm shadow-lg
        hover:shadow-xl hover:scale-105
        transition-all duration-200
        ${risk && risk > 70 ? 'animate-pulse-slow' : ''}
      `}
    >
      {/* Handles for connections */}
      <Handle
        type="target"
        position={Position.Top}
        className="w-3 h-3 bg-accent-primary border-2 border-bg-primary"
      />
      <Handle
        type="source"
        position={Position.Bottom}
        className="w-3 h-3 bg-accent-primary border-2 border-bg-primary"
      />

      {/* Risk indicator */}
      {risk !== undefined && risk > 0 && (
        <div
          className={`
            absolute -top-2 -right-2 w-7 h-7 rounded-full
            flex items-center justify-center text-xs font-bold
            shadow-lg
            ${risk >= 80 ? 'bg-gradient-to-br from-red-500 to-red-600 text-white' :
              risk >= 60 ? 'bg-gradient-to-br from-orange-500 to-orange-600 text-white' :
              risk >= 40 ? 'bg-gradient-to-br from-yellow-500 to-yellow-600 text-gray-900' :
              'bg-gradient-to-br from-green-500 to-green-600 text-white'}
          `}
        >
          {risk}
        </div>
      )}

      {/* Icon */}
      <div className="text-2xl mb-1 text-center">{getIcon()}</div>

      {/* Label or Address */}
      <div className="font-mono text-sm text-center text-text-primary mb-1">
        {label || truncateAddress(address)}
      </div>

      {/* Balance */}
      {balance !== undefined && (
        <div className="text-xs text-center text-accent-primary font-semibold">
          ₿ {balance.toFixed(4)}
        </div>
      )}

      {/* Tags */}
      {tags && tags.length > 0 && (
        <div className="flex flex-wrap gap-1 mt-2 justify-center">
          {tags.slice(0, 2).map((tag, idx) => (
            <span
              key={idx}
              className="text-xs px-2 py-0.5 rounded-full bg-accent-secondary/20 text-accent-secondary"
            >
              {tag}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

export default memo(WalletNode);
