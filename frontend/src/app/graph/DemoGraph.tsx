'use client';

import { useCallback, useEffect, useState, useRef } from 'react';
import {
  ArrowDownLeft, ArrowRight, ArrowUpRight, Building2, Compass, Eye, Maximize2,
  Minimize2, Minus, Network, Search, Tag, Wallet,
} from 'lucide-react';
import Link from 'next/link';
import { WorkspaceHeader, WorkspaceMetrics } from '@/components/layout/WorkspaceHeader';
import { ExplorerControls, useExplorerWheel } from '@/components/layout/ExplorerControls';

type GraphNode = {
  id: string;
  label: string;
  type: 'wallet' | 'vasp' | 'mixer';
  risk: number;
  x: number;
  y: number;
};

type GraphEdge = {
  source: string;
  target: string;
  value: number;
  label: string;
};

const centerX = 700;
const centerY = 415;

const nodes: GraphNode[] = [
  { id: '1', label: '0x74a2...c19e', type: 'wallet', risk: 73, x: centerX, y: centerY },
  { id: '2', label: 'Binance', type: 'vasp', risk: 15, x: centerX - 255, y: centerY - 178 },
  { id: '3', label: '0x9f21...8a4d', type: 'wallet', risk: 88, x: centerX + 255, y: centerY - 178 },
  { id: '4', label: 'Tornado.cash', type: 'mixer', risk: 95, x: centerX + 380, y: centerY },
  { id: '5', label: 'Coinbase', type: 'vasp', risk: 10, x: centerX - 255, y: centerY + 178 },
  { id: '6', label: '0x3c8b...2f7c', type: 'wallet', risk: 54, x: centerX + 255, y: centerY + 178 },
  { id: '7', label: 'KuCoin', type: 'vasp', risk: 20, x: centerX, y: centerY + 250 },
  { id: '8', label: '0x8a4d...f3b9', type: 'wallet', risk: 45, x: centerX - 380, y: centerY },
];

const edges: GraphEdge[] = [
  { source: '1', target: '2', value: 1.5, label: '1.5 ETH — 2024-07-12' },
  { source: '1', target: '3', value: 0.8, label: '0.8 ETH — 2024-07-11' },
  { source: '3', target: '4', value: 2.3, label: '2.3 ETH — 2024-07-10' },
  { source: '1', target: '5', value: 0.5, label: '0.5 ETH — 2024-07-09' },
  { source: '6', target: '7', value: 1.2, label: '1.2 ETH — 2024-07-08' },
  { source: '1', target: '6', value: 0.3, label: '0.3 ETH — 2024-07-07' },
  { source: '8', target: '2', value: 0.9, label: '0.9 ETH — 2024-07-06' },
  { source: '1', target: '8', value: 0.4, label: '0.4 ETH — 2024-07-05' },
];

function nodeType(node: GraphNode) {
  return node.id === '1' ? 'Investigation target' : node.type === 'vasp' ? 'Exchange' : node.type === 'mixer' ? 'Mixer' : 'Wallet';
}

function nodeTone(node: GraphNode) {
  if (node.type === 'mixer' || node.risk >= 80) return 'var(--crit)';
  if (node.type === 'vasp') return 'var(--good)';
  return 'var(--warn)';
}

export default function DemoGraph() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const minimapRef = useRef<HTMLCanvasElement>(null);
  const [selectedNode, setSelectedNode] = useState<GraphNode>(nodes[0]);
  const [entityQuery, setEntityQuery] = useState('');
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [isDragging, setIsDragging] = useState(false);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0 });
  const [showLabels, setShowLabels] = useState(true);
  const [showTxLabels, setShowTxLabels] = useState(false);
  const [minimapState, setMinimapState] = useState<'normal' | 'expanded' | 'minimized'>('normal');

  // Helper functions for drawing crisp vector icons inside 3D spheres
  const drawBankIcon = (ctx: CanvasRenderingContext2D, x: number, y: number, size: number) => {
    ctx.save();
    ctx.translate(x, y);
    ctx.fillStyle = '#ffffff';
    ctx.strokeStyle = '#ffffff';
    ctx.lineWidth = 1.6;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';

    // Pediment / Triangular roof
    ctx.beginPath();
    ctx.moveTo(-size * 0.72, -size * 0.15);
    ctx.lineTo(0, -size * 0.75);
    ctx.lineTo(size * 0.72, -size * 0.15);
    ctx.closePath();
    ctx.fill();

    // Architrave bar below roof
    ctx.beginPath();
    ctx.rect(-size * 0.75, -size * 0.12, size * 1.5, size * 0.14);
    ctx.fill();

    // 3 Classical Columns
    const colW = size * 0.2;
    const colH = size * 0.44;
    const colY = size * 0.05;
    [-size * 0.5, -colW / 2, size * 0.5 - colW].forEach(cx => {
      ctx.beginPath();
      ctx.rect(cx, colY, colW, colH);
      ctx.fill();
    });

    // Base podium
    ctx.beginPath();
    ctx.rect(-size * 0.8, size * 0.52, size * 1.6, size * 0.22);
    ctx.fill();

    ctx.restore();
  };

  const drawWalletIcon = (ctx: CanvasRenderingContext2D, x: number, y: number, size: number) => {
    ctx.save();
    ctx.translate(x, y);
    ctx.strokeStyle = '#ffffff';
    ctx.fillStyle = '#ffffff';
    ctx.lineWidth = 1.6;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';

    const w = size * 1.35;
    const h = size * 0.98;

    // Outer wallet body
    ctx.beginPath();
    ctx.roundRect(-w / 2, -h / 2, w, h, 3.5);
    ctx.stroke();

    // Top folded fold line
    ctx.beginPath();
    ctx.moveTo(-w / 2, -h * 0.14);
    ctx.lineTo(w * 0.05, -h * 0.14);
    ctx.stroke();

    // Clasp tab
    const tabW = w * 0.4;
    const tabH = h * 0.48;
    ctx.beginPath();
    ctx.roundRect(w / 2 - tabW, -tabH / 2, tabW + 1, tabH, 3);
    ctx.fillStyle = 'rgba(15, 23, 42, 0.45)';
    ctx.fill();
    ctx.stroke();

    // Clasp center button
    ctx.beginPath();
    ctx.arc(w / 2 - tabW * 0.48, 0, 1.8, 0, Math.PI * 2);
    ctx.fillStyle = '#ffffff';
    ctx.fill();

    ctx.restore();
  };

  const drawSwirlIcon = (ctx: CanvasRenderingContext2D, x: number, y: number, size: number) => {
    ctx.save();
    ctx.translate(x, y);
    ctx.strokeStyle = '#ffffff';
    ctx.lineWidth = 2.0;
    ctx.lineCap = 'round';

    // 3-arm logarithmic cyclone vortex
    for (let i = 0; i < 3; i++) {
      ctx.beginPath();
      const startAngle = (i * 2 * Math.PI) / 3;
      for (let t = 0; t <= 1; t += 0.08) {
        const r = size * (0.2 + 0.65 * t);
        const angle = startAngle + t * Math.PI * 1.25;
        const px = r * Math.cos(angle);
        const py = r * Math.sin(angle);
        if (t === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.stroke();
    }

    // Vortex center eye
    ctx.beginPath();
    ctx.arc(0, 0, 2.4, 0, Math.PI * 2);
    ctx.fillStyle = '#ffffff';
    ctx.fill();

    ctx.restore();
  };

  // Draw graph
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const draw = () => {
      const width = canvas.width;
      const height = canvas.height;
      const compact = canvas.clientWidth < 600;
      const labelSize = Math.max(15, 10.5 * width / Math.max(1, canvas.clientWidth));

      ctx.fillStyle = '#0a0d10';
      ctx.fillRect(0, 0, width, height);

      // Match the grid on the overview canvas.
      ctx.save();
      ctx.strokeStyle = 'rgba(182, 192, 204, 0.07)';
      ctx.lineWidth = 1;
      const gridSize = 40;
      for (let x = 0; x < width; x += gridSize) {
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, height);
        ctx.stroke();
      }
      for (let y = 0; y < height; y += gridSize) {
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(width, y);
        ctx.stroke();
      }
      ctx.restore();

      ctx.save();
      ctx.translate(pan.x, pan.y);
      ctx.scale(zoom, zoom);

      // 1. Draw Edges with Directional Glow & Pill Badges
      edges.forEach(edge => {
        const source = nodes.find(n => n.id === edge.source);
        const target = nodes.find(n => n.id === edge.target);
        if (!source || !target) return;

        const dx = target.x - source.x;
        const dy = target.y - source.y;
        const dist = Math.sqrt(dx * dx + dy * dy);
        if (dist === 0) return;

        const connected = edge.source === selectedNode.id || edge.target === selectedNode.id;
        const gradient = ctx.createLinearGradient(source.x, source.y, target.x, target.y);
        gradient.addColorStop(0, 'rgba(255, 180, 30, 0.55)');
        gradient.addColorStop(0.5, 'rgba(200, 220, 255, 0.20)');
        gradient.addColorStop(1, 'rgba(34, 211, 138, 0.55)');

        // Ambient edge glow line
        ctx.save();
        ctx.strokeStyle = connected ? 'rgba(245, 165, 36, 0.6)' : gradient;
        ctx.lineWidth = connected ? Math.max(3, edge.value * 2) : Math.max(2, edge.value * 2);
        ctx.lineCap = 'round';
        ctx.beginPath();
        ctx.moveTo(source.x, source.y);
        ctx.lineTo(target.x, target.y);
        ctx.stroke();
        ctx.restore();

        // Directional arrow head pointing to target sphere
        const angle = Math.atan2(dy, dx);
        const arrowSize = 10;
        const targetRadius = 38;
        const arrowDist = dist - (targetRadius + 6);
        const arrowX = source.x + (dx / dist) * arrowDist;
        const arrowY = source.y + (dy / dist) * arrowDist;

        ctx.save();
        ctx.fillStyle = 'rgba(255, 255, 255, 0.75)';
        ctx.beginPath();
        ctx.moveTo(arrowX, arrowY);
        ctx.lineTo(
          arrowX - arrowSize * Math.cos(angle - Math.PI / 6),
          arrowY - arrowSize * Math.sin(angle - Math.PI / 6)
        );
        ctx.lineTo(
          arrowX - (arrowSize * 0.6) * Math.cos(angle),
          arrowY - (arrowSize * 0.6) * Math.sin(angle)
        );
        ctx.lineTo(
          arrowX - arrowSize * Math.cos(angle + Math.PI / 6),
          arrowY - arrowSize * Math.sin(angle + Math.PI / 6)
        );
        ctx.closePath();
        ctx.fill();
        ctx.restore();

        // The inspector shows full dates. Keep the canvas labels compact.
        if (showTxLabels) {
          const mx = source.x + dx * 0.5;
          const my = source.y + dy * 0.5;
          const text = edge.value + ' ETH';

          ctx.save();
          ctx.font = '600 13px ui-monospace, SFMono-Regular, "JetBrains Mono", Menlo, monospace';
          const textMetrics = ctx.measureText(text);
          const padX = 12;
          const pillW = textMetrics.width + padX * 2;
          const pillH = 24;
          const pillX = mx - pillW / 2;
          const pillY = my - pillH / 2;

          // Pill shadow
          ctx.shadowColor = 'rgba(0, 0, 0, 0.85)';
          ctx.shadowBlur = 12;
          ctx.shadowOffsetY = 3;

          // Pill background with strong contrast
          ctx.fillStyle = 'rgba(10, 15, 26, 0.95)';
          ctx.beginPath();
          ctx.roundRect(pillX, pillY, pillW, pillH, 12);
          ctx.fill();

          // Pill border
          ctx.shadowColor = 'transparent';
          ctx.strokeStyle = 'rgba(255, 255, 255, 0.22)';
          ctx.lineWidth = 1;
          ctx.stroke();

          // Pill text
          ctx.fillStyle = '#f8fafc';
          ctx.textAlign = 'center';
          ctx.textBaseline = 'middle';
          ctx.fillText(text, mx, my + 0.5);
          ctx.restore();
        }
      });

      // 2. Draw Nodes with Ethereal Translucent Luminous Glow
      nodes.forEach(node => {
        const radius = 38;
        const isSelected = selectedNode?.id === node.id;
        const isSuspect = node.id === '1';

        // Vibrant 4-color palette configuration:
        // Green: VASP / Exchange
        // Orange/Yellow: Wallet
        // Red: Mixer / High Risk
        // Suspect: Gold/Amber
        let palette = {
          base: '#ffb020',
          light: '#ffe066',
          dark: '#8b5c0a',
          glowRGB: '255, 176, 32',
        };

        if (node.type === 'vasp') {
          palette = {
            base: '#22d38a',
            light: '#6ff5b8',
            dark: '#0d7a42',
            glowRGB: '34, 211, 138',
          };
        } else if (node.type === 'mixer' || node.risk >= 80) {
          palette = {
            base: '#ff4050',
            light: '#ff9ca5',
            dark: '#a01525',
            glowRGB: '255, 64, 80',
          };
        } else if (isSuspect) {
          palette = {
            base: '#ffaa00',
            light: '#ffe566',
            dark: '#a06800',
            glowRGB: '255, 170, 0',
          };
        }

        ctx.save();

        // A. Multi-layer Diffused Atmospheric Fog Glow (Ethereal light diffusing into deep space)
        const glowRadius = isSelected ? radius * 3.2 : radius * 2.6;
        const atmosphericBloom = ctx.createRadialGradient(
          node.x, node.y, radius * 0.2,
          node.x, node.y, glowRadius
        );
        atmosphericBloom.addColorStop(0, `rgba(${palette.glowRGB}, ${isSelected ? 0.65 : 0.42})`);
        atmosphericBloom.addColorStop(0.35, `rgba(${palette.glowRGB}, ${isSelected ? 0.32 : 0.18})`);
        atmosphericBloom.addColorStop(0.7, `rgba(${palette.glowRGB}, ${isSelected ? 0.12 : 0.05})`);
        atmosphericBloom.addColorStop(1, `rgba(${palette.glowRGB}, 0)`);
        ctx.fillStyle = atmosphericBloom;
        ctx.beginPath();
        ctx.arc(node.x, node.y, glowRadius, 0, Math.PI * 2);
        ctx.fill();

        // B. Translucent Luminous Nebula Body (Frosted Glowing Glass / Volumetric Light)
        const orbGrad = ctx.createRadialGradient(
          node.x - radius * 0.32,
          node.y - radius * 0.32,
          radius * 0.05,
          node.x,
          node.y,
          radius
        );
        orbGrad.addColorStop(0, 'rgba(255, 255, 255, 0.95)'); // soft apex highlight
        orbGrad.addColorStop(0.18, `rgba(${palette.glowRGB}, 0.85)`); // warm luminous core
        orbGrad.addColorStop(0.5, `rgba(${palette.glowRGB}, 0.55)`);  // translucent glowing mantle
        orbGrad.addColorStop(0.82, `rgba(${palette.glowRGB}, 0.25)`); // misty fog falloff
        orbGrad.addColorStop(1.0, `rgba(${palette.glowRGB}, 0.08)`);  // ethereal translucent edge

        ctx.fillStyle = orbGrad;
        ctx.beginPath();
        ctx.arc(node.x, node.y, radius, 0, Math.PI * 2);
        ctx.fill();

        // C. Inner Frosted Light Core (Radiant internal luminance)
        const innerCore = ctx.createRadialGradient(
          node.x, node.y, 0,
          node.x, node.y, radius * 0.75
        );
        innerCore.addColorStop(0, 'rgba(255, 255, 255, 0.40)');
        innerCore.addColorStop(0.5, `rgba(${palette.glowRGB}, 0.25)`);
        innerCore.addColorStop(1, `rgba(${palette.glowRGB}, 0.0)`);
        ctx.fillStyle = innerCore;
        ctx.beginPath();
        ctx.arc(node.x, node.y, radius * 0.75, 0, Math.PI * 2);
        ctx.fill();

        // D. Ethereal Frosted Rim & Ambient Light Refraction
        const softRim = ctx.createLinearGradient(
          node.x - radius, node.y - radius,
          node.x + radius, node.y + radius
        );
        softRim.addColorStop(0, 'rgba(255, 255, 255, 0.75)');
        softRim.addColorStop(0.4, `rgba(${palette.glowRGB}, 0.3)`);
        softRim.addColorStop(0.8, 'rgba(255, 255, 255, 0.1)');
        softRim.addColorStop(1, `rgba(${palette.glowRGB}, 0.45)`);
        ctx.strokeStyle = softRim;
        ctx.lineWidth = 1.6;
        ctx.stroke();

        // E. Luminous Selection Ring or Suspect Halo
        if (isSelected || isSuspect) {
          ctx.save();
          ctx.strokeStyle = isSelected ? '#ffffff' : palette.light;
          ctx.lineWidth = isSelected ? 2.5 : 1.8;
          ctx.shadowColor = `rgba(${palette.glowRGB}, 0.8)`;
          ctx.shadowBlur = 10;
          ctx.setLineDash(isSuspect && !isSelected ? [5, 4] : []);
          ctx.beginPath();
          ctx.arc(node.x, node.y, radius + (isSelected ? 7 : 6), 0, Math.PI * 2);
          ctx.stroke();
          ctx.restore();
        }

        // F. Floating Vector Icon inside the luminous fog
        ctx.save();
        ctx.shadowColor = 'rgba(0, 0, 0, 0.6)';
        ctx.shadowBlur = 6;
        const iconSize = radius * 0.46;
        if (node.type === 'vasp') {
          drawBankIcon(ctx, node.x, node.y, iconSize);
        } else if (node.type === 'mixer' || node.risk >= 80) {
          drawSwirlIcon(ctx, node.x, node.y, iconSize);
        } else {
          drawWalletIcon(ctx, node.x, node.y, iconSize);
        }
        ctx.restore();

        // G. Clean Node Labels with spacious layout and high legibility
        if (showLabels) {
          const typeLabel = isSuspect
            ? 'Suspect Wallet'
            : node.type === 'vasp'
              ? 'VASP / Exchange'
              : node.type === 'mixer'
                ? 'Mixer'
                : 'Wallet';

          // Entity Label (e.g. 0x74a2...c19e)
          ctx.save();
          ctx.shadowColor = 'rgba(0, 0, 0, 0.9)';
          ctx.shadowBlur = 6;
          ctx.shadowOffsetY = 1;
          ctx.fillStyle = '#f8fafc';
          ctx.font = `600 ${labelSize}px -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif`;
          ctx.textAlign = 'center';
          ctx.textBaseline = 'top';
          ctx.fillText(node.label, node.x, node.y + radius + 14);

          if (!compact) {
            ctx.fillStyle = '#94a3b8';
            ctx.font = '500 13px -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif';
            ctx.fillText(typeLabel, node.x, node.y + radius + 36);
          }
          ctx.restore();
        }

        ctx.restore();
      });

      ctx.restore();

      // === MINIMAP ===
      const miniCanvas = minimapRef.current;
      if (miniCanvas && nodes.length > 0 && minimapState !== 'minimized') {
        const mCtx = miniCanvas.getContext('2d');
        if (mCtx) {
          const mW = miniCanvas.width;
          const mH = miniCanvas.height;

          // Clear & fill minimap background
          mCtx.fillStyle = 'rgba(8, 14, 26, 0.92)';
          mCtx.fillRect(0, 0, mW, mH);

          // Compute bounding box of all nodes
          let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
          nodes.forEach(n => {
            if (n.x < minX) minX = n.x;
            if (n.y < minY) minY = n.y;
            if (n.x > maxX) maxX = n.x;
            if (n.y > maxY) maxY = n.y;
          });
          const pad = 60;
          minX -= pad; minY -= pad; maxX += pad; maxY += pad;
          const graphW = maxX - minX || 1;
          const graphH = maxY - minY || 1;
          const scale = Math.min((mW - 16) / graphW, (mH - 16) / graphH);
          const offX = (mW - graphW * scale) / 2;
          const offY = (mH - graphH * scale) / 2;

          const toMini = (x: number, y: number) => ({
            mx: (x - minX) * scale + offX,
            my: (y - minY) * scale + offY,
          });

          // Draw edges (thin lines)
          mCtx.strokeStyle = 'rgba(150, 180, 220, 0.25)';
          mCtx.lineWidth = 1;
          edges.forEach(edge => {
            const src = nodes.find(n => n.id === edge.source);
            const tgt = nodes.find(n => n.id === edge.target);
            if (!src || !tgt) return;
            const s = toMini(src.x, src.y);
            const t = toMini(tgt.x, tgt.y);
            mCtx.beginPath();
            mCtx.moveTo(s.mx, s.my);
            mCtx.lineTo(t.mx, t.my);
            mCtx.stroke();
          });

          // Draw nodes (small glowing dots)
          nodes.forEach(n => {
            const p = toMini(n.x, n.y);
            let col = '#ffb020';
            if (n.type === 'vasp') col = '#22d38a';
            else if (n.type === 'mixer' || n.risk >= 80) col = '#ff4050';
            else if (n.id === '1') col = '#ffaa00';

            mCtx.fillStyle = col;
            mCtx.beginPath();
            mCtx.arc(p.mx, p.my, selectedNode?.id === n.id ? 5 : 3.5, 0, Math.PI * 2);
            mCtx.fill();

            // Glow on minimap dots
            const glow = mCtx.createRadialGradient(p.mx, p.my, 2, p.mx, p.my, 8);
            glow.addColorStop(0, col + '55');
            glow.addColorStop(1, col + '00');
            mCtx.fillStyle = glow;
            mCtx.beginPath();
            mCtx.arc(p.mx, p.my, 8, 0, Math.PI * 2);
            mCtx.fill();
          });

          // Draw viewport rectangle
          const vpLeft = (-pan.x / zoom - minX) * scale + offX;
          const vpTop = (-pan.y / zoom - minY) * scale + offY;
          const vpW = (width / zoom) * scale;
          const vpH = (height / zoom) * scale;

          mCtx.strokeStyle = 'rgba(255, 255, 255, 0.75)';
          mCtx.lineWidth = 1.5;
          mCtx.setLineDash([4, 3]);
          mCtx.strokeRect(vpLeft, vpTop, vpW, vpH);
          mCtx.setLineDash([]);

          // Subtle fill on viewport area
          mCtx.fillStyle = 'rgba(100, 160, 255, 0.08)';
          mCtx.fillRect(vpLeft, vpTop, vpW, vpH);

          // Minimap border
          mCtx.strokeStyle = 'rgba(255, 255, 255, 0.12)';
          mCtx.lineWidth = 1;
          mCtx.strokeRect(0, 0, mW, mH);
        }
      }
    };

    draw();
    const observer = new ResizeObserver(draw);
    observer.observe(canvas);
    return () => observer.disconnect();
  }, [zoom, pan, selectedNode, showLabels, showTxLabels, minimapState]);

  const handleMouseDown = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const rect = canvas.getBoundingClientRect();
    const scaleX = canvas.width / rect.width;
    const scaleY = canvas.height / rect.height;
    const x = ((e.clientX - rect.left) * scaleX - pan.x) / zoom;
    const y = ((e.clientY - rect.top) * scaleY - pan.y) / zoom;

    const clickedNode = nodes.find(node => {
      const dx = x - node.x;
      const dy = y - node.y;
      return Math.sqrt(dx * dx + dy * dy) <= 42;
    });

    if (clickedNode) {
      setSelectedNode(clickedNode);
    } else {
      setIsDragging(true);
      setDragStart({ x: (e.clientX - rect.left) * scaleX - pan.x, y: (e.clientY - rect.top) * scaleY - pan.y });
    }
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (isDragging) {
      const canvas = canvasRef.current;
      if (!canvas) return;
      const rect = canvas.getBoundingClientRect();
      const scaleX = canvas.width / rect.width;
      const scaleY = canvas.height / rect.height;
      setPan({
        x: (e.clientX - rect.left) * scaleX - dragStart.x,
        y: (e.clientY - rect.top) * scaleY - dragStart.y,
      });
    }
  };

  const handleMouseUp = () => {
    setIsDragging(false);
  };

  const updateZoom = useCallback((value: number) => {
    const nextZoom = Math.max(0.5, Math.min(3, value));
    const focus = { x: 700, y: 450 };
    const ratio = nextZoom / zoom;
    setPan({ x: focus.x - (focus.x - pan.x) * ratio, y: focus.y - (focus.y - pan.y) * ratio });
    setZoom(nextZoom);
  }, [zoom, pan]);
  useExplorerWheel(canvasRef, zoom, updateZoom);

  const resetView = () => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  };

  const isMinimapDraggingRef = useRef(false);

  const handleMinimapPointer = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const miniCanvas = minimapRef.current;
    const canvas = canvasRef.current;
    if (!miniCanvas || !canvas || nodes.length === 0) return;

    const rect = miniCanvas.getBoundingClientRect();
    const mx = (e.clientX - rect.left) * (miniCanvas.width / rect.width);
    const my = (e.clientY - rect.top) * (miniCanvas.height / rect.height);

    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    nodes.forEach(n => {
      if (n.x < minX) minX = n.x;
      if (n.y < minY) minY = n.y;
      if (n.x > maxX) maxX = n.x;
      if (n.y > maxY) maxY = n.y;
    });
    const pad = 60;
    minX -= pad; minY -= pad; maxX += pad; maxY += pad;
    const graphW = maxX - minX || 1;
    const graphH = maxY - minY || 1;
    const scale = Math.min((miniCanvas.width - 16) / graphW, (miniCanvas.height - 16) / graphH);
    const offX = (miniCanvas.width - graphW * scale) / 2;
    const offY = (miniCanvas.height - graphH * scale) / 2;

    const worldX = minX + (mx - offX) / scale;
    const worldY = minY + (my - offY) / scale;

    setPan({
      x: canvas.width / 2 - worldX * zoom,
      y: canvas.height / 2 - worldY * zoom,
    });
  };

  const visibleNodes = nodes.filter(node =>
    (node.label + ' ' + nodeType(node)).toLowerCase().includes(entityQuery.trim().toLowerCase())
  );
  const connections = edges.flatMap(edge => {
    if (edge.source === selectedNode.id) return [{ edge, id: edge.target, incoming: false }];
    if (edge.target === selectedNode.id) return [{ edge, id: edge.source, incoming: true }];
    return [];
  });

  return (
    <main className="workspace-page custom-scrollbar">
      <div className="workspace-content explorer-page">
        <WorkspaceHeader
          icon={Network}
          title="Sample Wallet Graph"
          description="Inspect entities and follow the direction of transfers in a sample Ethereum network."
          actions={<Link className="btn-secondary" href="/graph">Trace a wallet <ArrowUpRight size={14} /></Link>}
        />
        <WorkspaceMetrics metrics={[
          { label: 'Entities', value: nodes.length, detail: <>{nodes.filter(node => node.type === 'vasp').length} exchanges</> },
          { label: 'Transfers', value: edges.length },
          { label: 'Total transferred', value: <>{edges.reduce((sum, edge) => sum + edge.value, 0).toFixed(1)} ETH</> },
          { label: 'Elevated risk', value: nodes.filter(node => node.risk >= 70).length, detail: 'Risk score of 70 or higher', tone: 'warn' },
        ]} />

        <div className="explorer-grid">
          <section className="panel explorer-stage" aria-labelledby="network-title">
            <div className="explorer-bar">
              <div className="flex items-center gap-2">
                <h2 id="network-title" className="font-semibold">Transaction network</h2>
                <span className="chain mono">SAMPLE · ETHEREUM</span>
              </div>
              <ExplorerControls zoom={zoom} onZoom={updateZoom} onReset={resetView} step={0.1}>
                <button className="mini-button" aria-pressed={showLabels} onClick={() => setShowLabels(value => !value)}><Eye size={14} /> Node labels</button>
                <button className="mini-button" aria-pressed={showTxLabels} onClick={() => setShowTxLabels(value => !value)}><Tag size={14} /> Transfer amounts</button>
              </ExplorerControls>
            </div>
            <div className="explorer-viewport">
              <canvas
                ref={canvasRef}
                className="explorer-plot"
                aria-label="Sample wallet transaction network"
                width={1400}
                height={900}
                style={{ cursor: isDragging ? 'grabbing' : 'grab' }}
                onMouseDown={handleMouseDown}
                onMouseMove={handleMouseMove}
                onMouseUp={handleMouseUp}
                onMouseLeave={handleMouseUp}
              />
              <div className="graph-minimap explorer-minimap" data-size={minimapState}>
                <div className="explorer-minimap-bar">
                  <Compass size={13} aria-hidden="true" />
                  <span>Minimap</span>
                  <div className="ml-auto flex gap-1">
                    <button className="icon-button" aria-label={minimapState === 'expanded' ? 'Shrink minimap' : 'Expand minimap'} onClick={() => setMinimapState(value => value === 'expanded' ? 'normal' : 'expanded')}>
                      {minimapState === 'expanded' ? <Minimize2 size={13} /> : <Maximize2 size={13} />}
                    </button>
                    {minimapState !== 'minimized' && <button className="icon-button" aria-label="Minimize minimap" onClick={() => setMinimapState('minimized')}><Minus size={13} /></button>}
                  </div>
                </div>
                {minimapState !== 'minimized' && (
                  <canvas
                    ref={minimapRef}
                    aria-label="Network minimap"
                    width={minimapState === 'expanded' ? 300 : 200}
                    height={minimapState === 'expanded' ? 190 : 125}
                    onMouseDown={event => { isMinimapDraggingRef.current = true; handleMinimapPointer(event); }}
                    onMouseMove={event => { if (isMinimapDraggingRef.current) handleMinimapPointer(event); }}
                    onMouseUp={() => { isMinimapDraggingRef.current = false; }}
                    onMouseLeave={() => { isMinimapDraggingRef.current = false; }}
                  />
                )}
              </div>
            </div>
            <div className="explorer-legend">
              <span><i style={{ background: 'var(--good)' }} /> Exchange</span>
              <span><i style={{ background: 'var(--warn)' }} /> Wallet</span>
              <span><i style={{ background: 'var(--crit)' }} /> Mixer or high-risk wallet</span>
              <span className="explorer-legend-end"><ArrowRight size={13} /> Transfer direction</span>
            </div>
          </section>

          <aside className="panel explorer-inspector" aria-label="Network inspector">
            <div className="explorer-bar"><h2 className="font-semibold">Entity inspector</h2></div>
            <div className="explorer-inspector-content custom-scrollbar">
              <div className="explorer-selection">
                <div className="flex items-center gap-2">
                  <span className="explorer-entity-icon" style={{ color: nodeTone(selectedNode) }}>
                    {selectedNode.type === 'vasp' ? <Building2 size={16} /> : <Wallet size={16} />}
                  </span>
                  <div className="min-w-0">
                    <h3 className="mono break-all font-semibold">{selectedNode.label}</h3>
                    <p className="text-xs text-ink-2">{nodeType(selectedNode)}</p>
                  </div>
                </div>
                <div className="mt-3 flex justify-between text-xs">
                  <span className="text-ink-1">Risk score</span>
                  <strong className="mono" style={{ color: nodeTone(selectedNode) }}>{selectedNode.risk}/100</strong>
                </div>
                <div className="explorer-score mt-2" aria-hidden="true"><i style={{ width: selectedNode.risk + '%', background: nodeTone(selectedNode) }} /></div>
              </div>

              <section aria-labelledby="connections-title">
                <h3 id="connections-title" className="explorer-subtitle">Direct connections <span>{connections.length}</span></h3>
                <ul className="explorer-list">
                  {connections.map(({ edge, id, incoming }) => {
                    const node = nodes.find(entry => entry.id === id);
                    if (!node) return null;
                    const direction = incoming ? 'Received' : 'Sent';
                    return (
                      <li key={id}>
                        <button className="explorer-row" onClick={() => setSelectedNode(node)}>
                          <span className="explorer-entity-icon text-ink-2">{incoming ? <ArrowDownLeft size={14} /> : <ArrowUpRight size={14} />}</span>
                          <span className="min-w-0 flex-1">
                            <strong className="block truncate">{node.label}</strong>
                            <small>{direction} · {edge.label.split(' — ')[1]}</small>
                          </span>
                          <span className="mono whitespace-nowrap text-xs text-ink-1">{edge.value} ETH</span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </section>

              <section aria-labelledby="entity-directory-title">
                <h3 className="explorer-subtitle" id="entity-directory-title">All entities <span>{visibleNodes.length}</span></h3>
                <div className="workspace-search mb-2">
                  <Search size={14} aria-hidden="true" />
                  <input className="themed-input" type="search" aria-label="Find an entity" placeholder="Find an entity…" value={entityQuery} onChange={event => setEntityQuery(event.target.value)} />
                </div>
                {visibleNodes.length ? (
                  <ul className="explorer-list">
                    {visibleNodes.map(node => (
                      <li key={node.id}>
                        <button className="explorer-row" aria-pressed={selectedNode.id === node.id} onClick={() => setSelectedNode(node)}>
                          <span className="explorer-dot" style={{ background: nodeTone(node) }} />
                          <span className="min-w-0 flex-1"><strong className="block truncate">{node.label}</strong><small>{nodeType(node)}</small></span>
                          <span className="mono text-xs text-ink-1">{node.risk}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <div className="workspace-empty py-5">
                    <strong>No matching entities</strong>
                    <button className="btn-secondary" onClick={() => setEntityQuery('')}>Clear search</button>
                  </div>
                )}
              </section>
            </div>
          </aside>
        </div>
      </div>
    </main>
  );
}
