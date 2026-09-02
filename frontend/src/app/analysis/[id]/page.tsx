'use client';

import { useState, useEffect } from 'react';
import Link from 'next/link';
import { Node, Edge } from 'reactflow';
import GraphCanvas from '@/components/graph/GraphCanvas';
import LeftPanel from '@/components/panels/LeftPanel';
import RightPanel from '@/components/panels/RightPanel';

export default function AnalysisPage({ params }: { params: Promise<{ id: string }> }) {
  const [selectedNode, setSelectedNode] = useState<Node | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [analysisId, setAnalysisId] = useState<string>('');

  // Unwrap params Promise
  useEffect(() => {
    params.then((resolved) => setAnalysisId(resolved.id));
  }, [params]);

  // Mock graph data - will be replaced with API call
  const mockNodes: Node[] = [
    {
      id: '1',
      type: 'wallet',
      position: { x: 250, y: 0 },
      data: {
        address: '0x742d35Cc6634C0532925a3b844Bc9e7595f',
        type: 'suspect',
        balance: 12.5487,
        risk: 73,
        label: 'Suspect Wallet',
        tags: ['High Risk'],
      },
    },
    {
      id: '2',
      type: 'wallet',
      position: { x: 100, y: 150 },
      data: {
        address: '0x8b3f21a4c7e9d2f6b3a1e5c8d9f2a4b6',
        type: 'intermediary',
        balance: 5.2341,
        risk: 45,
      },
    },
    {
      id: '3',
      type: 'wallet',
      position: { x: 400, y: 150 },
      data: {
        address: '0x9c4e32b5d8f0a3e7c4b2f6d0a3e8b7c9',
        type: 'mixer',
        balance: 8.7654,
        risk: 65,
        label: 'Mixer',
        tags: ['Tumbler'],
      },
    },
    {
      id: '4',
      type: 'wallet',
      position: { x: 250, y: 300 },
      data: {
        address: '0xBinance934728947329847329847',
        type: 'vasp',
        balance: 1234.5678,
        risk: 10,
        label: 'Binance',
        icon: '🏦',
        tags: ['Exchange', 'Verified'],
      },
    },
  ];

  const mockEdges: Edge[] = [
    {
      id: 'e1-2',
      source: '1',
      target: '2',
      animated: true,
      style: { stroke: '#00d9ff', strokeWidth: 2 },
      label: '2.5 ETH',
      labelStyle: { fill: '#00d9ff', fontSize: 10 },
    },
    {
      id: 'e1-3',
      source: '1',
      target: '3',
      animated: true,
      style: { stroke: '#f59e0b', strokeWidth: 2 },
      label: '1.2 ETH',
      labelStyle: { fill: '#f59e0b', fontSize: 10 },
    },
    {
      id: 'e2-4',
      source: '2',
      target: '4',
      animated: true,
      style: { stroke: '#10b981', strokeWidth: 3 },
      label: '2.5 ETH',
      labelStyle: { fill: '#10b981', fontSize: 10 },
    },
    {
      id: 'e3-4',
      source: '3',
      target: '4',
      animated: true,
      style: { stroke: '#10b981', strokeWidth: 2 },
      label: '1.2 ETH',
      labelStyle: { fill: '#10b981', fontSize: 10 },
    },
  ];

  const handleNodeClick = (node: Node) => {
    setSelectedNode(node);
  };

  return (
    <div className="h-screen flex flex-col bg-bg-primary">
      {/* Top Bar */}
      <div className="h-14 border-b border-slate-700 flex items-center px-4 bg-bg-secondary">
        <Link
          href="/"
          className="flex items-center gap-2 text-text-secondary hover:text-accent-primary transition-colors"
        >
          <span>←</span>
          <span>Back</span>
        </Link>

        <div className="flex-1 flex items-center justify-center">
          <div className="flex items-center gap-4">
            <span className="text-text-secondary">Case:</span>
            <span className="font-mono text-accent-primary">#{params.id}</span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button className="px-3 py-1 bg-bg-tertiary rounded hover:bg-bg-hover transition-colors text-sm">
            View: Graph ▾
          </button>
          <button className="px-3 py-1 bg-bg-tertiary rounded hover:bg-bg-hover transition-colors text-sm">
            📤 Export
          </button>
          <button className="px-3 py-1 bg-accent-primary text-bg-primary rounded hover:bg-accent-primary/90 transition-colors text-sm font-semibold">
            🔗 Share
          </button>
        </div>
      </div>

      {/* Main Content */}
      <div className="flex-1 flex overflow-hidden">
        {/* Left Panel */}
        <LeftPanel />

        {/* Graph Canvas */}
        <div className="flex-1 relative">
          {isLoading ? (
            <div className="absolute inset-0 flex items-center justify-center bg-bg-primary">
              <div className="text-center">
                <div className="spinner mb-4"></div>
                <div className="text-text-secondary">Loading analysis...</div>
              </div>
            </div>
          ) : (
            <GraphCanvas
              nodes={mockNodes}
              edges={mockEdges}
              onNodeClick={handleNodeClick}
            />
          )}

          {/* Floating Info Card */}
          <div className="absolute top-4 right-4 glass-card p-4 max-w-xs">
            <h3 className="font-bold mb-2 text-accent-primary">ANALYSIS SUMMARY</h3>
            <div className="text-sm space-y-2">
              <div className="flex justify-between">
                <span className="text-text-secondary">Status:</span>
                <span className="text-accent-success">✓ Complete</span>
              </div>
              <div className="flex justify-between">
                <span className="text-text-secondary">VASP Found:</span>
                <span className="text-text-primary">Binance</span>
              </div>
              <div className="flex justify-between">
                <span className="text-text-secondary">Confidence:</span>
                <span className="text-accent-primary">87.3%</span>
              </div>
              <div className="flex justify-between">
                <span className="text-text-secondary">Risk Level:</span>
                <span className="text-accent-danger">High (73)</span>
              </div>
              <div className="flex justify-between">
                <span className="text-text-secondary">Path:</span>
                <span className="text-text-primary">2 hops</span>
              </div>
            </div>
          </div>
        </div>

        {/* Right Panel */}
        <RightPanel selectedNode={selectedNode} />
      </div>

      {/* Bottom Timeline Panel (Optional) */}
      <div className="h-48 border-t border-slate-700 bg-bg-secondary p-4">
        <h3 className="text-sm font-bold mb-2 text-text-primary">TRANSACTION TIMELINE</h3>
        <div className="flex items-center gap-2 h-full">
          <button className="p-2 bg-bg-tertiary rounded hover:bg-bg-hover transition-colors">
            ◀
          </button>
          <div className="flex-1 relative h-20">
            {/* Timeline visualization would go here */}
            <div className="absolute inset-0 flex items-center">
              <div className="w-full h-1 bg-slate-700 relative">
                <div className="absolute top-1/2 -translate-y-1/2 left-[20%] w-3 h-3 rounded-full bg-accent-danger"></div>
                <div className="absolute top-1/2 -translate-y-1/2 left-[40%] w-3 h-3 rounded-full bg-accent-warning"></div>
                <div className="absolute top-1/2 -translate-y-1/2 left-[60%] w-3 h-3 rounded-full bg-accent-info"></div>
                <div className="absolute top-1/2 -translate-y-1/2 left-[80%] w-3 h-3 rounded-full bg-accent-success"></div>
              </div>
            </div>
          </div>
          <button className="p-2 bg-bg-tertiary rounded hover:bg-bg-hover transition-colors">
            ▶
          </button>
        </div>
      </div>
    </div>
  );
}
