'use client';

import { useRef, useEffect, useState } from 'react';
import { LayoutGrid, Download, ZoomIn, ZoomOut } from 'lucide-react';

type TreemapNode = {
  id: string;
  name: string;
  value: number;
  risk: number;
  type: 'vasp' | 'wallet' | 'mixer';
  children?: TreemapNode[];
};

type Rectangle = {
  x: number;
  y: number;
  width: number;
  height: number;
  node: TreemapNode;
};

export default function TreemapView() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [rectangles, setRectangles] = useState<Rectangle[]>([]);
  const [hoveredRect, setHoveredRect] = useState<Rectangle | null>(null);
  const [selectedRect, setSelectedRect] = useState<Rectangle | null>(null);
  const [zoom, setZoom] = useState(1);

  const data: TreemapNode = {
    id: 'root',
    name: 'All Entities',
    value: 1000,
    risk: 0,
    type: 'vasp',
    children: [
      {
        id: 'high-risk',
        name: 'High Risk',
        value: 350,
        risk: 85,
        type: 'mixer',
        children: [
          { id: 'tornado', name: 'Tornado.cash', value: 180, risk: 95, type: 'mixer' },
          { id: 'garantex', name: 'Garantex', value: 120, risk: 94, type: 'vasp' },
          { id: 'blender', name: 'Blender.io', value: 50, risk: 92, type: 'mixer' },
        ],
      },
      {
        id: 'medium-risk',
        name: 'Medium Risk',
        value: 280,
        risk: 55,
        type: 'vasp',
        children: [
          { id: 'huobi', name: 'Huobi', value: 120, risk: 61, type: 'vasp' },
          { id: 'kucoin', name: 'KuCoin', value: 90, risk: 54, type: 'vasp' },
          { id: 'wallet-cluster', name: 'Wallet Cluster A', value: 70, risk: 45, type: 'wallet' },
        ],
      },
      {
        id: 'low-risk',
        name: 'Low Risk',
        value: 370,
        risk: 18,
        type: 'vasp',
        children: [
          { id: 'binance', name: 'Binance', value: 150, risk: 15, type: 'vasp' },
          { id: 'coinbase', name: 'Coinbase', value: 130, risk: 10, type: 'vasp' },
          { id: 'kraken', name: 'Kraken', value: 90, risk: 20, type: 'vasp' },
        ],
      },
    ],
  };

  // Squarify treemap algorithm
  const squarify = (node: TreemapNode, x: number, y: number, width: number, height: number): Rectangle[] => {
    if (!node.children || node.children.length === 0) {
      return [{ x, y, width, height, node }];
    }

    const rects: Rectangle[] = [];
    const children = [...node.children].sort((a, b) => b.value - a.value);
    const totalValue = children.reduce((sum, child) => sum + child.value, 0);

    let currentX = x;
    let currentY = y;
    let remainingWidth = width;
    let remainingHeight = height;

    children.forEach((child, index) => {
      const ratio = child.value / totalValue;

      if (width > height) {
        const childWidth = remainingWidth * (child.value / children.slice(index).reduce((s, c) => s + c.value, 0));
        const childRects = squarify(child, currentX, currentY, childWidth, height);
        rects.push(...childRects);
        currentX += childWidth;
        remainingWidth -= childWidth;
      } else {
        const childHeight = remainingHeight * (child.value / children.slice(index).reduce((s, c) => s + c.value, 0));
        const childRects = squarify(child, currentX, currentY, width, childHeight);
        rects.push(...childRects);
        currentY += childHeight;
        remainingHeight -= childHeight;
      }
    });

    return rects;
  };

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const padding = 40;
    const rects = squarify(data, padding, padding, (canvas.width - padding * 2) * zoom, (canvas.height - padding * 2) * zoom);
    setRectangles(rects);
  }, [zoom]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const width = canvas.width;
    const height = canvas.height;

    // Clear
    ctx.fillStyle = '#0a0d10';
    ctx.fillRect(0, 0, width, height);

    // Draw rectangles
    rectangles.forEach(rect => {
      const isHovered = hoveredRect?.node.id === rect.node.id;
      const isSelected = selectedRect?.node.id === rect.node.id;

      // Color based on risk
      let color = '#57c78a';
      if (rect.node.risk >= 80) color = '#ef4c4c';
      else if (rect.node.risk >= 60) color = '#f5a524';

      // Draw rectangle
      const gradient = ctx.createLinearGradient(rect.x, rect.y, rect.x + rect.width, rect.y + rect.height);
      gradient.addColorStop(0, color);
      gradient.addColorStop(1, color + 'cc');

      ctx.fillStyle = gradient;
      ctx.fillRect(rect.x, rect.y, rect.width, rect.height);

      // Draw border
      ctx.strokeStyle = isSelected ? '#fff' : isHovered ? color : 'rgba(10, 13, 16, 0.8)';
      ctx.lineWidth = isSelected ? 3 : isHovered ? 2 : 1;
      ctx.strokeRect(rect.x, rect.y, rect.width, rect.height);

      // Draw text if rectangle is large enough
      if (rect.width > 60 && rect.height > 40) {
        ctx.fillStyle = 'rgba(10, 13, 16, 0.8)';
        ctx.fillRect(rect.x + 4, rect.y + 4, rect.width - 8, 50);

        ctx.fillStyle = '#e6ebf1';
        ctx.font = 'bold 12px sans-serif';
        ctx.textAlign = 'left';
        ctx.fillText(
          rect.node.name.length > 15 ? rect.node.name.slice(0, 15) + '...' : rect.node.name,
          rect.x + 8,
          rect.y + 20
        );

        ctx.fillStyle = '#b6c0cc';
        ctx.font = '110px monospace';
        ctx.fillText(`$${(rect.node.value / 10).toFixed(1)}M`, rect.x + 8, rect.y + 36);

        ctx.fillStyle = color;
        ctx.font = 'bold 10px sans-serif';
        ctx.fillText(`Risk: ${rect.node.risk}`, rect.x + 8, rect.y + 50);
      }

      // Detailed tooltip for hovered
      if (isHovered && rect.width > 100 && rect.height > 100) {
        const tooltipX = rect.x + rect.width / 2;
        const tooltipY = rect.y + rect.height / 2;

        ctx.fillStyle = 'rgba(15, 19, 23, 0.95)';
        ctx.fillRect(tooltipX - 80, tooltipY - 40, 160, 80);
        ctx.strokeStyle = color;
        ctx.lineWidth = 2;
        ctx.strokeRect(tooltipX - 80, tooltipY - 40, 160, 80);

        ctx.fillStyle = '#e6ebf1';
        ctx.font = 'bold 13px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText(rect.node.name, tooltipX, tooltipY - 15);

        ctx.font = '12px monospace';
        ctx.fillText(`Value: $${(rect.node.value / 10).toFixed(2)}M`, tooltipX, tooltipY + 5);

        ctx.fillStyle = color;
        ctx.font = 'bold 12px sans-serif';
        ctx.fillText(`Risk: ${rect.node.risk}/100`, tooltipX, tooltipY + 25);
      }
    });

  }, [rectangles, hoveredRect, selectedRect]);

  const handleMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const rect = canvas.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;

    const found = rectangles.find(r =>
      x >= r.x && x <= r.x + r.width &&
      y >= r.y && y <= r.y + r.height
    );

    setHoveredRect(found || null);
  };

  const handleClick = () => {
    if (hoveredRect) {
      setSelectedRect(hoveredRect);
    }
  };

  const totalValue = data.children?.reduce((sum, child) => sum + child.value, 0) || 0;
  const highRiskValue = data.children?.find(c => c.id === 'high-risk')?.value || 0;

  return (
    <div style={{ padding: '32px', background: 'var(--bg-0)', minHeight: '100vh' }}>
      <div style={{ maxWidth: '1600px', margin: '0 auto' }}>
        {/* Header */}
        <div style={{ marginBottom: '24px' }}>
          <h1 style={{ fontSize: '28px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '8px' }}>
            Risk Distribution Treemap
          </h1>
          <p style={{ fontSize: '13px', color: 'var(--ink-3)' }}>
            Hierarchical visualization of entity value and risk levels
          </p>
        </div>

        {/* Stats */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '16px', marginBottom: '24px' }}>
          <div className="panel" style={{ padding: '20px', border: '1px solid var(--line)' }}>
            <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '8px', letterSpacing: '0.05em' }}>
              TOTAL VALUE
            </div>
            <div style={{ fontSize: '28px', fontWeight: '700', color: 'var(--accent)' }}>
              ${(totalValue / 10).toFixed(1)}M
            </div>
          </div>

          <div className="panel" style={{ padding: '20px', border: '1px solid var(--line)' }}>
            <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '8px', letterSpacing: '0.05em' }}>
              HIGH RISK PORTION
            </div>
            <div style={{ fontSize: '28px', fontWeight: '700', color: 'var(--crit)' }}>
              {((highRiskValue / totalValue) * 100).toFixed(0)}%
            </div>
          </div>

          <div className="panel" style={{ padding: '20px', border: '1px solid var(--line)' }}>
            <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '8px', letterSpacing: '0.05em' }}>
              ENTITIES
            </div>
            <div style={{ fontSize: '28px', fontWeight: '700', color: 'var(--info)' }}>
              {rectangles.length}
            </div>
          </div>
        </div>

        {/* Treemap Canvas */}
        <div className="panel" style={{ padding: '24px', border: '1px solid var(--line)' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
            <h3 style={{ fontSize: '15px', fontWeight: '600', color: 'var(--ink-0)' }}>
              Hierarchical Map
            </h3>
            <div style={{ display: 'flex', gap: '8px' }}>
              <button
                className="icon-button"
                onClick={() => setZoom(z => Math.max(1, z - 0.2))}
              >
                <ZoomOut size={14} />
              </button>
              <span style={{ fontSize: '13px', color: 'var(--ink-2)', padding: '0 8px', fontFamily: 'var(--font-jetbrains-mono)' }}>
                {Math.round(zoom * 100)}%
              </span>
              <button
                className="icon-button"
                onClick={() => setZoom(z => Math.min(3, z + 0.2))}
              >
                <ZoomIn size={14} />
              </button>
              <button className="mini-button">
                <Download size={12} /> Export
              </button>
            </div>
          </div>

          <canvas
            ref={canvasRef}
            width={1400}
            height={700}
            style={{ width: '100%', cursor: 'pointer', display: 'block' }}
            onMouseMove={handleMouseMove}
            onClick={handleClick}
          />

          {/* Legend */}
          <div style={{ marginTop: '24px', display: 'flex', justifyContent: 'center', gap: '32px', fontSize: '12px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <div style={{ width: '16px', height: '16px', background: '#57c78a', borderRadius: '3px' }} />
              <span style={{ color: 'var(--ink-2)' }}>Low Risk (0-59)</span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <div style={{ width: '16px', height: '16px', background: '#f5a524', borderRadius: '3px' }} />
              <span style={{ color: 'var(--ink-2)' }}>Medium Risk (60-79)</span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <div style={{ width: '16px', height: '16px', background: '#ef4c4c', borderRadius: '3px' }} />
              <span style={{ color: 'var(--ink-2)' }}>High Risk (80-100)</span>
            </div>
          </div>
        </div>

        {/* Selected Details */}
        {selectedRect && (
          <div className="panel" style={{ padding: '24px', border: '1px solid var(--line)', marginTop: '24px' }}>
            <h3 style={{ fontSize: '15px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '16px' }}>
              Selected Entity
            </h3>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '16px' }}>
              <div>
                <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginBottom: '4px', fontWeight: '600', letterSpacing: '0.05em' }}>
                  NAME
                </div>
                <div style={{ fontSize: '14px', fontWeight: '600', color: 'var(--ink-0)' }}>
                  {selectedRect.node.name}
                </div>
              </div>
              <div>
                <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginBottom: '4px', fontWeight: '600', letterSpacing: '0.05em' }}>
                  VALUE
                </div>
                <div style={{ fontSize: '14px', fontWeight: '600', color: 'var(--ink-0)', fontFamily: 'var(--font-jetbrains-mono)' }}>
                  ${(selectedRect.node.value / 10).toFixed(2)}M
                </div>
              </div>
              <div>
                <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginBottom: '4px', fontWeight: '600', letterSpacing: '0.05em' }}>
                  RISK SCORE
                </div>
                <div style={{
                  fontSize: '18px',
                  fontWeight: '700',
                  color: selectedRect.node.risk >= 80 ? 'var(--crit)' : selectedRect.node.risk >= 60 ? 'var(--warn)' : 'var(--good)',
                }}>
                  {selectedRect.node.risk}/100
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
