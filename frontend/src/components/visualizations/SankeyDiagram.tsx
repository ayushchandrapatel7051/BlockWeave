'use client';

import { useRef, useEffect, useState } from 'react';
import { MoveRight as TrendingRight, Download, Maximize2, Filter } from 'lucide-react';

type SankeyNode = {
  id: string;
  name: string;
  type: 'source' | 'intermediate' | 'destination';
  risk: number;
};

type SankeyLink = {
  source: string;
  target: string;
  value: number;
};

export default function SankeyDiagram() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [hoveredNode, setHoveredNode] = useState<string | null>(null);
  const [hoveredLink, setHoveredLink] = useState<{ source: string; target: string } | null>(null);
  const [selectedNode, setSelectedNode] = useState<string | null>(null);

  const nodes: SankeyNode[] = [
    { id: 'wallet1', name: '0x74a2...c19e', type: 'source', risk: 73 },
    { id: 'wallet2', name: '0x9f21...8a4d', type: 'source', risk: 88 },
    { id: 'mixer1', name: 'Tornado.cash', type: 'intermediate', risk: 95 },
    { id: 'mixer2', name: 'Blender.io', type: 'intermediate', risk: 92 },
    { id: 'exchange1', name: 'Binance', type: 'intermediate', risk: 15 },
    { id: 'exchange2', name: 'Coinbase', type: 'intermediate', risk: 10 },
    { id: 'dest1', name: 'Garantex', type: 'destination', risk: 94 },
    { id: 'dest2', name: 'KuCoin', type: 'destination', risk: 38 },
    { id: 'dest3', name: 'Kraken', type: 'destination', risk: 15 },
  ];

  const links: SankeyLink[] = [
    { source: 'wallet1', target: 'mixer1', value: 2.3 },
    { source: 'wallet1', target: 'exchange1', value: 1.5 },
    { source: 'wallet2', target: 'mixer2', value: 1.8 },
    { source: 'mixer1', target: 'dest1', value: 1.9 },
    { source: 'mixer1', target: 'exchange2', value: 0.4 },
    { source: 'mixer2', target: 'dest1', value: 1.2 },
    { source: 'mixer2', target: 'dest2', value: 0.6 },
    { source: 'exchange1', target: 'dest2', value: 0.8 },
    { source: 'exchange1', target: 'dest3', value: 0.7 },
    { source: 'exchange2', target: 'dest3', value: 0.4 },
  ];

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const width = canvas.width;
    const height = canvas.height;
    const padding = 80;

    // Clear
    ctx.fillStyle = '#0a0d10';
    ctx.fillRect(0, 0, width, height);

    // Group nodes by type
    const sourceNodes = nodes.filter(n => n.type === 'source');
    const intermediateNodes = nodes.filter(n => n.type === 'intermediate');
    const destNodes = nodes.filter(n => n.type === 'destination');

    // Calculate node positions
    const nodePositions = new Map<string, { x: number; y: number; height: number }>();

    const columnWidth = (width - padding * 2) / 2;
    const nodeWidth = 20;

    // Position source nodes
    const sourceSpacing = (height - padding * 2) / (sourceNodes.length + 1);
    sourceNodes.forEach((node, i) => {
      const totalOutflow = links.filter(l => l.source === node.id).reduce((sum, l) => sum + l.value, 0);
      nodePositions.set(node.id, {
        x: padding,
        y: padding + sourceSpacing * (i + 1),
        height: Math.max(30, totalOutflow * 30),
      });
    });

    // Position intermediate nodes
    const intermediateSpacing = (height - padding * 2) / (intermediateNodes.length + 1);
    intermediateNodes.forEach((node, i) => {
      const totalFlow = links.filter(l => l.target === node.id).reduce((sum, l) => sum + l.value, 0);
      nodePositions.set(node.id, {
        x: padding + columnWidth,
        y: padding + intermediateSpacing * (i + 1),
        height: Math.max(30, totalFlow * 30),
      });
    });

    // Position destination nodes
    const destSpacing = (height - padding * 2) / (destNodes.length + 1);
    destNodes.forEach((node, i) => {
      const totalInflow = links.filter(l => l.target === node.id).reduce((sum, l) => sum + l.value, 0);
      nodePositions.set(node.id, {
        x: padding + columnWidth * 2,
        y: padding + destSpacing * (i + 1),
        height: Math.max(30, totalInflow * 30),
      });
    });

    // Draw links
    links.forEach(link => {
      const sourcePos = nodePositions.get(link.source);
      const targetPos = nodePositions.get(link.target);
      if (!sourcePos || !targetPos) return;

      const isHovered = hoveredLink?.source === link.source && hoveredLink?.target === link.target;
      const sourceNode = nodes.find(n => n.id === link.source);
      const targetNode = nodes.find(n => n.id === link.target);

      // Calculate link color based on risk
      let color = '#57c78a';
      if (sourceNode && sourceNode.risk >= 80) color = '#ef4c4c';
      else if (sourceNode && sourceNode.risk >= 60) color = '#f5a524';

      const linkHeight = link.value * 30;

      // Bezier curve for flow
      const startX = sourcePos.x + nodeWidth;
      const startY = sourcePos.y;
      const endX = targetPos.x;
      const endY = targetPos.y;
      const controlX1 = startX + (endX - startX) * 0.5;
      const controlX2 = startX + (endX - startX) * 0.5;

      // Draw flow path
      ctx.save();
      ctx.globalAlpha = isHovered ? 0.8 : 0.3;

      const gradient = ctx.createLinearGradient(startX, startY, endX, endY);
      gradient.addColorStop(0, color);
      gradient.addColorStop(1, color + '80');
      ctx.fillStyle = gradient;

      ctx.beginPath();
      ctx.moveTo(startX, startY - linkHeight / 2);
      ctx.bezierCurveTo(
        controlX1, startY - linkHeight / 2,
        controlX2, endY - linkHeight / 2,
        endX, endY - linkHeight / 2
      );
      ctx.lineTo(endX, endY + linkHeight / 2);
      ctx.bezierCurveTo(
        controlX2, endY + linkHeight / 2,
        controlX1, startY + linkHeight / 2,
        startX, startY + linkHeight / 2
      );
      ctx.closePath();
      ctx.fill();

      ctx.restore();

      // Draw value label on hover
      if (isHovered) {
        const midX = (startX + endX) / 2;
        const midY = (startY + endY) / 2;

        ctx.fillStyle = 'rgba(15, 19, 23, 0.95)';
        ctx.fillRect(midX - 40, midY - 15, 80, 30);
        ctx.strokeStyle = color;
        ctx.lineWidth = 1;
        ctx.strokeRect(midX - 40, midY - 15, 80, 30);

        ctx.fillStyle = '#e6ebf1';
        ctx.font = '12px monospace';
        ctx.textAlign = 'center';
        ctx.fillText(`${link.value.toFixed(2)} ETH`, midX, midY + 5);
      }
    });

    // Draw nodes
    nodes.forEach(node => {
      const pos = nodePositions.get(node.id);
      if (!pos) return;

      const isHovered = hoveredNode === node.id;
      const isSelected = selectedNode === node.id;

      // Node color based on risk
      let color = '#57c78a';
      if (node.risk >= 80) color = '#ef4c4c';
      else if (node.risk >= 60) color = '#f5a524';

      // Draw node rectangle
      ctx.fillStyle = color;
      ctx.fillRect(pos.x, pos.y - pos.height / 2, nodeWidth, pos.height);

      // Draw border
      if (isSelected || isHovered) {
        ctx.strokeStyle = isSelected ? '#fff' : color;
        ctx.lineWidth = isSelected ? 3 : 2;
        ctx.strokeRect(pos.x, pos.y - pos.height / 2, nodeWidth, pos.height);
      }

      // Draw label
      ctx.fillStyle = '#e6ebf1';
      ctx.font = '12px sans-serif';
      ctx.textAlign = node.type === 'source' ? 'right' : 'left';
      const labelX = node.type === 'source' ? pos.x - 10 : pos.x + nodeWidth + 10;
      ctx.fillText(node.name, labelX, pos.y + 4);

      // Draw risk score
      if (isHovered || isSelected) {
        ctx.fillStyle = 'rgba(15, 19, 23, 0.95)';
        ctx.fillRect(labelX - 30, pos.y - 30, 60, 20);
        ctx.strokeStyle = color;
        ctx.lineWidth = 1;
        ctx.strokeRect(labelX - 30, pos.y - 30, 60, 20);

        ctx.fillStyle = color;
        ctx.font = 'bold 11px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText(`Risk: ${node.risk}`, labelX, pos.y - 15);
      }
    });

  }, [nodes, links, hoveredNode, hoveredLink, selectedNode]);

  const handleMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const rect = canvas.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;

    // Check if hovering over a node (simplified hit detection)
    let foundNode: string | null = null;
    // You would implement proper hit detection here based on nodePositions

    setHoveredNode(foundNode);
  };

  const handleClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (hoveredNode) {
      setSelectedNode(hoveredNode);
    }
  };

  const totalFlow = links.reduce((sum, link) => sum + link.value, 0);
  const highRiskFlow = links
    .filter(link => {
      const sourceNode = nodes.find(n => n.id === link.source);
      return sourceNode && sourceNode.risk >= 80;
    })
    .reduce((sum, link) => sum + link.value, 0);

  return (
    <div style={{ padding: '32px', background: 'var(--bg-0)', minHeight: '100vh' }}>
      <div style={{ maxWidth: '1600px', margin: '0 auto' }}>
        {/* Header */}
        <div style={{ marginBottom: '24px' }}>
          <h1 style={{ fontSize: '28px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '8px' }}>
            Money Flow Analysis
          </h1>
          <p style={{ fontSize: '13px', color: 'var(--ink-3)' }}>
            Sankey diagram visualization of fund movements between entities
          </p>
        </div>

        {/* Stats */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '16px', marginBottom: '24px' }}>
          <div className="panel" style={{ padding: '20px', border: '1px solid var(--line)' }}>
            <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '8px', letterSpacing: '0.05em' }}>
              TOTAL FLOW
            </div>
            <div style={{ fontSize: '28px', fontWeight: '700', color: 'var(--accent)' }}>
              {totalFlow.toFixed(2)}
            </div>
            <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginTop: '4px' }}>
              ETH
            </div>
          </div>

          <div className="panel" style={{ padding: '20px', border: '1px solid var(--line)' }}>
            <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '8px', letterSpacing: '0.05em' }}>
              HIGH RISK FLOW
            </div>
            <div style={{ fontSize: '28px', fontWeight: '700', color: 'var(--crit)' }}>
              {highRiskFlow.toFixed(2)}
            </div>
            <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginTop: '4px' }}>
              ETH ({((highRiskFlow / totalFlow) * 100).toFixed(0)}%)
            </div>
          </div>

          <div className="panel" style={{ padding: '20px', border: '1px solid var(--line)' }}>
            <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '8px', letterSpacing: '0.05em' }}>
              ENTITIES
            </div>
            <div style={{ fontSize: '28px', fontWeight: '700', color: 'var(--info)' }}>
              {nodes.length}
            </div>
            <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginTop: '4px' }}>
              tracked
            </div>
          </div>

          <div className="panel" style={{ padding: '20px', border: '1px solid var(--line)' }}>
            <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '8px', letterSpacing: '0.05em' }}>
              TRANSFERS
            </div>
            <div style={{ fontSize: '28px', fontWeight: '700', color: 'var(--good)' }}>
              {links.length}
            </div>
            <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginTop: '4px' }}>
              transactions
            </div>
          </div>
        </div>

        {/* Sankey Canvas */}
        <div className="panel" style={{ padding: '32px', border: '1px solid var(--line)' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '24px' }}>
            <h3 style={{ fontSize: '15px', fontWeight: '600', color: 'var(--ink-0)' }}>
              Flow Diagram
            </h3>
            <div style={{ display: 'flex', gap: '8px' }}>
              <button className="mini-button">
                <Filter size={12} /> Filter
              </button>
              <button className="mini-button">
                <Download size={12} /> Export
              </button>
            </div>
          </div>

          <canvas
            ref={canvasRef}
            width={1400}
            height={600}
            style={{ width: '100%', cursor: 'pointer', display: 'block' }}
            onMouseMove={handleMouseMove}
            onClick={handleClick}
          />

          {/* Legend */}
          <div style={{ marginTop: '24px', display: 'flex', justifyContent: 'center', gap: '32px', fontSize: '12px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <div style={{ width: '20px', height: '8px', background: '#57c78a', borderRadius: '2px' }} />
              <span style={{ color: 'var(--ink-2)' }}>Low Risk (0-59)</span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <div style={{ width: '20px', height: '8px', background: '#f5a524', borderRadius: '2px' }} />
              <span style={{ color: 'var(--ink-2)' }}>Medium Risk (60-79)</span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <div style={{ width: '20px', height: '8px', background: '#ef4c4c', borderRadius: '2px' }} />
              <span style={{ color: 'var(--ink-2)' }}>High Risk (80-100)</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
