'use client';

import { useEffect, useState, useRef } from 'react';
import { Network, ZoomIn, ZoomOut, Maximize2, Layers, Eye, EyeOff } from 'lucide-react';

type GraphNode = {
  id: string;
  label: string;
  type: 'wallet' | 'vasp' | 'mixer';
  risk: number;
  x: number;
  y: number;
  vx?: number;
  vy?: number;
};

type GraphEdge = {
  source: string;
  target: string;
  value: number;
  label: string;
};

export default function GraphPage() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [nodes, setNodes] = useState<GraphNode[]>([]);
  const [edges, setEdges] = useState<GraphEdge[]>([]);
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [isDragging, setIsDragging] = useState(false);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0 });
  const [showLabels, setShowLabels] = useState(true);
  const animationRef = useRef<number>();

  // Generate sample graph data with physics
  useEffect(() => {
    const centerX = 600;
    const centerY = 400;

    const sampleNodes: GraphNode[] = [
      { id: '1', label: '0x74a2...c19e', type: 'wallet', risk: 73, x: centerX, y: centerY, vx: 0, vy: 0 },
      { id: '2', label: 'Binance', type: 'vasp', risk: 15, x: centerX - 200, y: centerY - 150, vx: 0, vy: 0 },
      { id: '3', label: '0x9f21...8a4d', type: 'wallet', risk: 88, x: centerX + 200, y: centerY - 150, vx: 0, vy: 0 },
      { id: '4', label: 'Tornado.cash', type: 'mixer', risk: 95, x: centerX + 300, y: centerY, vx: 0, vy: 0 },
      { id: '5', label: 'Coinbase', type: 'vasp', risk: 10, x: centerX - 200, y: centerY + 150, vx: 0, vy: 0 },
      { id: '6', label: '0x3c8b...2f7c', type: 'wallet', risk: 54, x: centerX + 200, y: centerY + 150, vx: 0, vy: 0 },
      { id: '7', label: 'KuCoin', type: 'vasp', risk: 20, x: centerX, y: centerY + 200, vx: 0, vy: 0 },
      { id: '8', label: '0x8a4d...f3b9', type: 'wallet', risk: 45, x: centerX - 300, y: centerY, vx: 0, vy: 0 },
    ];

    const sampleEdges: GraphEdge[] = [
      { source: '1', target: '2', value: 1.5, label: '1.5 ETH' },
      { source: '1', target: '3', value: 0.8, label: '0.8 ETH' },
      { source: '3', target: '4', value: 2.3, label: '2.3 ETH' },
      { source: '1', target: '5', value: 0.5, label: '0.5 ETH' },
      { source: '6', target: '7', value: 1.2, label: '1.2 ETH' },
      { source: '1', target: '6', value: 0.3, label: '0.3 ETH' },
      { source: '8', target: '2', value: 0.9, label: '0.9 ETH' },
      { source: '1', target: '8', value: 0.4, label: '0.4 ETH' },
    ];

    setNodes(sampleNodes);
    setEdges(sampleEdges);
  }, []);

  // Draw graph
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const draw = () => {
      const width = canvas.width;
      const height = canvas.height;

      ctx.clearRect(0, 0, width, height);
      ctx.save();
      ctx.translate(pan.x, pan.y);
      ctx.scale(zoom, zoom);

      // Draw edges with gradient
      edges.forEach(edge => {
        const source = nodes.find(n => n.id === edge.source);
        const target = nodes.find(n => n.id === edge.target);
        if (!source || !target) return;

        const gradient = ctx.createLinearGradient(source.x, source.y, target.x, target.y);
        gradient.addColorStop(0, 'rgba(245, 165, 36, 0.3)');
        gradient.addColorStop(1, 'rgba(245, 165, 36, 0.1)');

        ctx.strokeStyle = gradient;
        ctx.lineWidth = Math.max(1.5, edge.value * 1.5);
        ctx.lineCap = 'round';
        ctx.beginPath();
        ctx.moveTo(source.x, source.y);
        ctx.lineTo(target.x, target.y);
        ctx.stroke();

        // Draw arrow
        const angle = Math.atan2(target.y - source.y, target.x - source.x);
        const arrowSize = 8;
        const dx = target.x - source.x;
        const dy = target.y - source.y;
        const dist = Math.sqrt(dx * dx + dy * dy);
        const arrowX = source.x + (dx / dist) * (dist - 25);
        const arrowY = source.y + (dy / dist) * (dist - 25);

        ctx.fillStyle = 'rgba(245, 165, 36, 0.5)';
        ctx.beginPath();
        ctx.moveTo(arrowX, arrowY);
        ctx.lineTo(
          arrowX - arrowSize * Math.cos(angle - Math.PI / 6),
          arrowY - arrowSize * Math.sin(angle - Math.PI / 6)
        );
        ctx.lineTo(
          arrowX - arrowSize * Math.cos(angle + Math.PI / 6),
          arrowY - arrowSize * Math.sin(angle + Math.PI / 6)
        );
        ctx.closePath();
        ctx.fill();
      });

      // Draw nodes
      nodes.forEach(node => {
        const radius = 22;

        // Node glow effect
        if (selectedNode?.id === node.id) {
          const glowGradient = ctx.createRadialGradient(node.x, node.y, radius, node.x, node.y, radius + 10);
          glowGradient.addColorStop(0, 'rgba(245, 165, 36, 0.3)');
          glowGradient.addColorStop(1, 'rgba(245, 165, 36, 0)');
          ctx.fillStyle = glowGradient;
          ctx.beginPath();
          ctx.arc(node.x, node.y, radius + 10, 0, Math.PI * 2);
          ctx.fill();
        }

        // Node color based on type and risk
        let color = '#f5a524';
        if (node.type === 'vasp') color = '#57c78a';
        if (node.type === 'mixer') color = '#ef4c4c';
        if (node.risk >= 80) color = '#ef4c4c';
        else if (node.risk >= 60) color = '#f5a524';

        // Draw node circle with gradient
        const nodeGradient = ctx.createRadialGradient(node.x - 5, node.y - 5, 0, node.x, node.y, radius);
        nodeGradient.addColorStop(0, color);
        nodeGradient.addColorStop(1, color + 'cc');

        ctx.fillStyle = nodeGradient;
        ctx.beginPath();
        ctx.arc(node.x, node.y, radius, 0, Math.PI * 2);
        ctx.fill();

        // Draw node border
        ctx.strokeStyle = selectedNode?.id === node.id ? '#fff' : 'rgba(15, 19, 23, 0.8)';
        ctx.lineWidth = selectedNode?.id === node.id ? 3 : 2;
        ctx.stroke();

        // Draw risk score
        ctx.fillStyle = 'rgba(15, 19, 23, 0.9)';
        ctx.font = 'bold 12px sans-serif';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(node.risk.toString(), node.x, node.y);

        // Draw label
        if (showLabels) {
          ctx.fillStyle = '#e6ebf1';
          ctx.font = '11px monospace';
          ctx.textAlign = 'center';
          ctx.fillText(node.label, node.x, node.y + radius + 15);
        }
      });

      ctx.restore();
    };

    draw();
  }, [nodes, edges, zoom, pan, selectedNode, showLabels]);

  const handleMouseDown = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const rect = canvas.getBoundingClientRect();
    const x = (e.clientX - rect.left - pan.x) / zoom;
    const y = (e.clientY - rect.top - pan.y) / zoom;

    const clickedNode = nodes.find(node => {
      const dx = x - node.x;
      const dy = y - node.y;
      return Math.sqrt(dx * dx + dy * dy) <= 22;
    });

    if (clickedNode) {
      setSelectedNode(clickedNode);
    } else {
      setIsDragging(true);
      setDragStart({ x: e.clientX - pan.x, y: e.clientY - pan.y });
    }
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (isDragging) {
      setPan({
        x: e.clientX - dragStart.x,
        y: e.clientY - dragStart.y,
      });
    }
  };

  const handleMouseUp = () => {
    setIsDragging(false);
  };

  const handleWheel = (e: React.WheelEvent<HTMLCanvasElement>) => {
    e.preventDefault();
    const delta = e.deltaY > 0 ? 0.9 : 1.1;
    setZoom(prev => Math.max(0.5, Math.min(3, prev * delta)));
  };

  return (
    <main className="workspace" style={{ gridColumn: '2', gridRow: '2', display: 'flex' }}>
      {/* Left Sidebar */}
      <div style={{
        width: '280px',
        borderRight: '1px solid var(--line)',
        background: 'var(--bg-1)',
        display: 'flex',
        flexDirection: 'column',
      }}>
        <div style={{ padding: '24px 20px', borderBottom: '1px solid var(--line)' }}>
          <h3 style={{ fontSize: '15px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '16px' }}>
            Graph Controls
          </h3>

          {/* Zoom Controls */}
          <div style={{ marginBottom: '20px' }}>
            <label style={{ display: 'block', fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '10px', letterSpacing: '0.05em' }}>
              ZOOM
            </label>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <button
                className="icon-button"
                onClick={() => setZoom(prev => Math.max(0.5, prev - 0.1))}
                style={{ width: '36px', height: '36px' }}
              >
                <ZoomOut size={16} />
              </button>
              <div style={{
                flex: 1,
                textAlign: 'center',
                fontSize: '13px',
                fontWeight: '600',
                color: 'var(--ink-0)',
                fontFamily: 'var(--font-jetbrains-mono)',
              }}>
                {Math.round(zoom * 100)}%
              </div>
              <button
                className="icon-button"
                onClick={() => setZoom(prev => Math.min(3, prev + 0.1))}
                style={{ width: '36px', height: '36px' }}
              >
                <ZoomIn size={16} />
              </button>
            </div>
          </div>

          {/* View Options */}
          <div style={{ marginBottom: '20px' }}>
            <label style={{ display: 'block', fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '10px', letterSpacing: '0.05em' }}>
              VIEW OPTIONS
            </label>
            <button
              onClick={() => setShowLabels(!showLabels)}
              style={{
                width: '100%',
                padding: '10px 12px',
                background: showLabels ? 'var(--bg-3)' : 'var(--bg-2)',
                border: `1px solid ${showLabels ? 'var(--accent)' : 'var(--line-strong)'}`,
                borderRadius: '6px',
                color: 'var(--ink-0)',
                fontSize: '13px',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
                cursor: 'pointer',
                transition: 'all 0.15s',
              }}
            >
              {showLabels ? <Eye size={14} /> : <EyeOff size={14} />}
              {showLabels ? 'Hide' : 'Show'} Labels
            </button>
          </div>

          <button
            onClick={() => {
              setZoom(1);
              setPan({ x: 0, y: 0 });
            }}
            style={{
              width: '100%',
              padding: '10px 12px',
              background: 'var(--bg-2)',
              border: '1px solid var(--line-strong)',
              borderRadius: '6px',
              color: 'var(--ink-0)',
              fontSize: '13px',
              fontWeight: '500',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '8px',
              cursor: 'pointer',
              transition: 'all 0.15s',
            }}
            onMouseEnter={(e) => e.currentTarget.style.borderColor = 'var(--accent)'}
            onMouseLeave={(e) => e.currentTarget.style.borderColor = 'var(--line-strong)'}
          >
            <Maximize2 size={14} />
            Reset View
          </button>
        </div>

        {/* Selected Node Info */}
        <div style={{ flex: 1, overflow: 'auto', padding: '20px' }} className="custom-scrollbar">
          {selectedNode ? (
            <div>
              <label style={{ display: 'block', fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '12px', letterSpacing: '0.05em' }}>
                SELECTED NODE
              </label>
              <div style={{
                padding: '16px',
                background: 'var(--bg-2)',
                border: '1px solid var(--line-strong)',
                borderRadius: '8px',
              }}>
                <div className="mono" style={{ fontSize: '13px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '12px', wordBreak: 'break-all' }}>
                  {selectedNode.label}
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', fontSize: '12px' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <span style={{ color: 'var(--ink-3)' }}>Type:</span>
                    <span style={{ color: 'var(--ink-0)', textTransform: 'capitalize', fontWeight: '500' }}>
                      {selectedNode.type}
                    </span>
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <span style={{ color: 'var(--ink-3)' }}>Risk Score:</span>
                    <span style={{
                      fontWeight: '700',
                      color: selectedNode.risk >= 80 ? 'var(--crit)' : selectedNode.risk >= 60 ? 'var(--warn)' : 'var(--good)',
                    }}>
                      {selectedNode.risk}/100
                    </span>
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <span style={{ color: 'var(--ink-3)' }}>Connections:</span>
                    <span style={{ color: 'var(--ink-0)', fontWeight: '500' }}>
                      {edges.filter(e => e.source === selectedNode.id || e.target === selectedNode.id).length}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          ) : (
            <div style={{ textAlign: 'center', color: 'var(--ink-3)', padding: '20px 0' }}>
              <Network size={32} style={{ marginBottom: '12px', opacity: 0.5 }} />
              <div style={{ fontSize: '13px' }}>
                Click on a node to view details
              </div>
            </div>
          )}

          {/* Legend */}
          <div style={{ marginTop: '24px' }}>
            <label style={{ display: 'block', fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '12px', letterSpacing: '0.05em' }}>
              LEGEND
            </label>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <div style={{ width: '16px', height: '16px', borderRadius: '50%', background: '#57c78a', flexShrink: 0 }} />
                <span style={{ fontSize: '12px', color: 'var(--ink-1)' }}>VASP / Exchange</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <div style={{ width: '16px', height: '16px', borderRadius: '50%', background: '#f5a524', flexShrink: 0 }} />
                <span style={{ fontSize: '12px', color: 'var(--ink-1)' }}>Wallet</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <div style={{ width: '16px', height: '16px', borderRadius: '50%', background: '#ef4c4c', flexShrink: 0 }} />
                <span style={{ fontSize: '12px', color: 'var(--ink-1)' }}>Mixer / High Risk</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Main Canvas Area */}
      <div style={{ flex: 1, position: 'relative', background: 'var(--bg-0)' }}>
        <canvas
          ref={canvasRef}
          width={1400}
          height={900}
          style={{ width: '100%', height: '100%', cursor: isDragging ? 'grabbing' : 'grab' }}
          onMouseDown={handleMouseDown}
          onMouseMove={handleMouseMove}
          onMouseUp={handleMouseUp}
          onMouseLeave={handleMouseUp}
          onWheel={handleWheel}
        />

        {/* Stats Overlay */}
        <div style={{
          position: 'absolute',
          top: '20px',
          left: '20px',
          padding: '16px',
          background: 'rgba(15, 19, 23, 0.95)',
          border: '1px solid var(--line)',
          borderRadius: '8px',
          backdropFilter: 'blur(10px)',
        }}>
          <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '8px', letterSpacing: '0.05em' }}>
            NETWORK STATS
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px', fontSize: '12px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: '16px' }}>
              <span style={{ color: 'var(--ink-2)' }}>Nodes:</span>
              <span style={{ color: 'var(--ink-0)', fontWeight: '600' }}>{nodes.length}</span>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: '16px' }}>
              <span style={{ color: 'var(--ink-2)' }}>Edges:</span>
              <span style={{ color: 'var(--ink-0)', fontWeight: '600' }}>{edges.length}</span>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: '16px' }}>
              <span style={{ color: 'var(--ink-2)' }}>High Risk:</span>
              <span style={{ color: 'var(--crit)', fontWeight: '600' }}>
                {nodes.filter(n => n.risk >= 70).length}
              </span>
            </div>
          </div>
        </div>
      </div>
    </main>
  );
}
