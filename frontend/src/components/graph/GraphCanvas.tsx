'use client';

import { useCallback } from 'react';
import ReactFlow, {
  Node,
  Edge,
  Background,
  Controls,
  MiniMap,
  useNodesState,
  useEdgesState,
  ConnectionMode,
  Panel,
} from 'reactflow';
import 'reactflow/dist/style.css';
import WalletNode from './WalletNode';

const nodeTypes = {
  wallet: WalletNode,
};

interface GraphCanvasProps {
  nodes: Node[];
  edges: Edge[];
  onNodeClick?: (node: Node) => void;
}

export default function GraphCanvas({ nodes: initialNodes, edges: initialEdges, onNodeClick }: GraphCanvasProps) {
  const [nodes, setNodes, onNodesChange] = useNodesState(initialNodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(initialEdges);

  const handleNodeClick = useCallback(
    (event: React.MouseEvent, node: Node) => {
      if (onNodeClick) {
        onNodeClick(node);
      }
    },
    [onNodeClick]
  );

  return (
    <div className="w-full h-full bg-bg-primary">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeClick={handleNodeClick}
        nodeTypes={nodeTypes}
        connectionMode={ConnectionMode.Loose}
        fitView
        attributionPosition="bottom-left"
        className="bg-bg-primary"
        minZoom={0.1}
        maxZoom={4}
      >
        {/* Animated grid background */}
        <Background
          color="#1e293b"
          gap={20}
          size={1}
          variant="dots"
          className="opacity-50"
        />

        {/* Zoom/Pan controls */}
        <Controls
          className="bg-bg-secondary border border-slate-700 rounded-lg"
          showInteractive={false}
        />

        {/* Mini-map navigation */}
        <MiniMap
          className="bg-bg-secondary border-2 border-slate-700 rounded-lg"
          nodeColor={(node) => {
            const risk = node.data?.risk || 0;
            if (risk >= 80) return '#ef4444';
            if (node.data?.type === 'vasp') return '#10b981';
            if (node.data?.type === 'suspect') return '#f59e0b';
            return '#3b82f6';
          }}
          maskColor="rgba(10, 14, 39, 0.7)"
        />

        {/* Custom overlay panel */}
        <Panel position="top-left" className="bg-bg-secondary/90 backdrop-blur-md rounded-lg p-3 border border-slate-700">
          <div className="text-sm text-text-secondary">
            <div className="flex items-center gap-2 mb-2">
              <div className="w-3 h-3 rounded-full bg-accent-danger"></div>
              <span>Suspect Wallet</span>
            </div>
            <div className="flex items-center gap-2 mb-2">
              <div className="w-3 h-3 rounded-full bg-accent-success"></div>
              <span>VASP / Exchange</span>
            </div>
            <div className="flex items-center gap-2 mb-2">
              <div className="w-3 h-3 rounded-full bg-accent-warning"></div>
              <span>Mixer / Tumbler</span>
            </div>
            <div className="flex items-center gap-2">
              <div className="w-3 h-3 rounded-full bg-node-default"></div>
              <span>Intermediary</span>
            </div>
          </div>
        </Panel>
      </ReactFlow>
    </div>
  );
}
