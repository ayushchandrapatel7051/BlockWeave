'use client';

import { useEffect, useState, useRef } from 'react';
import {
  Network,
  ZoomIn,
  ZoomOut,
  Maximize2,
  Minimize2,
  Minus,
  RotateCcw,
  Layers,
  Eye,
  EyeOff,
  Tag,
  Compass,
  ChevronUp,
} from 'lucide-react';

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
  const minimapRef = useRef<HTMLCanvasElement>(null);
  const [nodes, setNodes] = useState<GraphNode[]>([]);
  const [edges, setEdges] = useState<GraphEdge[]>([]);
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [isDragging, setIsDragging] = useState(false);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0 });
  const [showLabels, setShowLabels] = useState(true);
  const [showTxLabels, setShowTxLabels] = useState(false);
  const [minimapState, setMinimapState] = useState<'normal' | 'expanded' | 'minimized'>('normal');
  const animationRef = useRef<number>();

  // Generate sample graph data with physics
  useEffect(() => {
    const centerX = 600;
    const centerY = 400;

    const sampleNodes: GraphNode[] = [
      { id: '1', label: '0x74a2...c19e', type: 'wallet', risk: 73, x: centerX, y: centerY, vx: 0, vy: 0 },
      { id: '2', label: 'Binance', type: 'vasp', risk: 15, x: centerX - 220, y: centerY - 160, vx: 0, vy: 0 },
      { id: '3', label: '0x9f21...8a4d', type: 'wallet', risk: 88, x: centerX + 220, y: centerY - 160, vx: 0, vy: 0 },
      { id: '4', label: 'Tornado.cash', type: 'mixer', risk: 95, x: centerX + 320, y: centerY, vx: 0, vy: 0 },
      { id: '5', label: 'Coinbase', type: 'vasp', risk: 10, x: centerX - 220, y: centerY + 160, vx: 0, vy: 0 },
      { id: '6', label: '0x3c8b...2f7c', type: 'wallet', risk: 54, x: centerX + 220, y: centerY + 160, vx: 0, vy: 0 },
      { id: '7', label: 'KuCoin', type: 'vasp', risk: 20, x: centerX, y: centerY + 220, vx: 0, vy: 0 },
      { id: '8', label: '0x8a4d...f3b9', type: 'wallet', risk: 45, x: centerX - 320, y: centerY, vx: 0, vy: 0 },
    ];

    const sampleEdges: GraphEdge[] = [
      { source: '1', target: '2', value: 1.5, label: '1.5 ETH — 2024-07-12' },
      { source: '1', target: '3', value: 0.8, label: '0.8 ETH — 2024-07-11' },
      { source: '3', target: '4', value: 2.3, label: '2.3 ETH — 2024-07-10' },
      { source: '1', target: '5', value: 0.5, label: '0.5 ETH — 2024-07-09' },
      { source: '6', target: '7', value: 1.2, label: '1.2 ETH — 2024-07-08' },
      { source: '1', target: '6', value: 0.3, label: '0.3 ETH — 2024-07-07' },
      { source: '8', target: '2', value: 0.9, label: '0.9 ETH — 2024-07-06' },
      { source: '1', target: '8', value: 0.4, label: '0.4 ETH — 2024-07-05' },
    ];

    setNodes(sampleNodes);
    setEdges(sampleEdges);
  }, []);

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

      // Distinct blue-navy canvas background tint
      ctx.fillStyle = '#0c1424';
      ctx.fillRect(0, 0, width, height);

      // Radial vignette to add depth
      const vignette = ctx.createRadialGradient(width / 2, height / 2, width * 0.15, width / 2, height / 2, width * 0.7);
      vignette.addColorStop(0, 'rgba(16, 28, 50, 0.4)');
      vignette.addColorStop(1, 'rgba(4, 8, 16, 0.6)');
      ctx.fillStyle = vignette;
      ctx.fillRect(0, 0, width, height);

      // Subtle tech grid with blue tint
      ctx.save();
      ctx.strokeStyle = 'rgba(100, 160, 255, 0.04)';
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

        // Line gradient from source to target
        const gradient = ctx.createLinearGradient(source.x, source.y, target.x, target.y);
        gradient.addColorStop(0, 'rgba(255, 180, 30, 0.55)');
        gradient.addColorStop(0.5, 'rgba(200, 220, 255, 0.20)');
        gradient.addColorStop(1, 'rgba(34, 211, 138, 0.55)');

        // Ambient edge glow line
        ctx.save();
        ctx.strokeStyle = gradient;
        ctx.lineWidth = Math.max(2, edge.value * 2);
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

        // Transaction Amount + Date Pill / Badge along the line (hidden by default, toggled via showTxLabels)
        if (showTxLabels) {
          const mx = source.x + dx * 0.5;
          const my = source.y + dy * 0.5;
          const text = edge.label;

          ctx.save();
          ctx.font = '600 13px ui-monospace, SFMono-Regular, "JetBrains Mono", Menlo, monospace';
          const textMetrics = ctx.measureText(text);
          const padX = 12;
          const padY = 6;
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
          ctx.font = '600 15px -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif';
          ctx.textAlign = 'center';
          ctx.textBaseline = 'top';
          ctx.fillText(node.label, node.x, node.y + radius + 14);

          // Type Subtitle (e.g. Suspect Wallet) with gap to prevent collision
          ctx.fillStyle = '#94a3b8';
          ctx.font = '500 13px -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif';
          ctx.fillText(typeLabel, node.x, node.y + radius + 36);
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
  }, [nodes, edges, zoom, pan, selectedNode, showLabels, showTxLabels, minimapState]);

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

  const handleWheel = (e: React.WheelEvent<HTMLCanvasElement>) => {
    e.preventDefault();
    const delta = e.deltaY > 0 ? 0.9 : 1.1;
    setZoom(prev => Math.max(0.5, Math.min(3, prev * delta)));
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

  return (
    <main className="workspace" style={{ gridColumn: '2', gridRow: '2', display: 'flex', height: '100%', overflow: 'hidden' }}>
      {/* Left Sidebar */}
      <div style={{
        width: '280px',
        borderRight: '1px solid rgba(255, 255, 255, 0.08)',
        background: 'rgba(13, 17, 23, 0.95)',
        backdropFilter: 'blur(16px)',
        display: 'flex',
        flexDirection: 'column',
      }}>
        <div style={{ padding: '24px 20px', borderBottom: '1px solid rgba(255, 255, 255, 0.08)' }}>
          <h3 style={{ fontSize: '15px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '16px', letterSpacing: '-0.01em' }}>
            Graph Controls
          </h3>

          {/* Zoom Controls */}
          <div style={{ marginBottom: '20px' }}>
            <label style={{ display: 'block', fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '10px', letterSpacing: '0.06em' }}>
              ZOOM
            </label>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <button
                className="icon-button"
                onClick={() => setZoom(prev => Math.max(0.5, prev - 0.1))}
                style={{
                  width: '36px',
                  height: '36px',
                  borderRadius: '6px',
                  border: '1px solid rgba(255, 255, 255, 0.08)',
                  background: 'rgba(255, 255, 255, 0.03)',
                }}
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
                padding: '6px 0',
                background: 'rgba(0, 0, 0, 0.3)',
                borderRadius: '6px',
                border: '1px solid rgba(255, 255, 255, 0.06)',
              }}>
                {Math.round(zoom * 100)}%
              </div>
              <button
                className="icon-button"
                onClick={() => setZoom(prev => Math.min(3, prev + 0.1))}
                style={{
                  width: '36px',
                  height: '36px',
                  borderRadius: '6px',
                  border: '1px solid rgba(255, 255, 255, 0.08)',
                  background: 'rgba(255, 255, 255, 0.03)',
                }}
              >
                <ZoomIn size={16} />
              </button>
            </div>
          </div>

          {/* View Options */}
          <div style={{ marginBottom: '20px' }}>
            <label style={{ display: 'block', fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '10px', letterSpacing: '0.06em' }}>
              VIEW OPTIONS
            </label>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              <button
                onClick={() => setShowLabels(!showLabels)}
                style={{
                  width: '100%',
                  padding: '9px 12px',
                  background: showLabels ? 'rgba(255, 176, 32, 0.12)' : 'rgba(255, 255, 255, 0.04)',
                  border: `1px solid ${showLabels ? 'rgba(255, 176, 32, 0.4)' : 'rgba(255, 255, 255, 0.08)'}`,
                  borderRadius: '6px',
                  color: showLabels ? '#ffb020' : 'var(--ink-0)',
                  fontSize: '13px',
                  fontWeight: '500',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '8px',
                  cursor: 'pointer',
                  transition: 'all 0.15s ease',
                }}
              >
                {showLabels ? <Eye size={14} /> : <EyeOff size={14} />}
                {showLabels ? 'Hide' : 'Show'} Node Labels
              </button>

              <button
                onClick={() => setShowTxLabels(!showTxLabels)}
                style={{
                  width: '100%',
                  padding: '9px 12px',
                  background: showTxLabels ? 'rgba(34, 211, 138, 0.12)' : 'rgba(255, 255, 255, 0.04)',
                  border: `1px solid ${showTxLabels ? 'rgba(34, 211, 138, 0.4)' : 'rgba(255, 255, 255, 0.08)'}`,
                  borderRadius: '6px',
                  color: showTxLabels ? '#22d38a' : 'var(--ink-0)',
                  fontSize: '13px',
                  fontWeight: '500',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '8px',
                  cursor: 'pointer',
                  transition: 'all 0.15s ease',
                }}
              >
                <Tag size={14} />
                {showTxLabels ? 'Hide' : 'Show'} Tx Labels
              </button>
            </div>
          </div>

          <button
            onClick={() => {
              setZoom(1);
              setPan({ x: 0, y: 0 });
            }}
            style={{
              width: '100%',
              padding: '10px 12px',
              background: 'rgba(255, 255, 255, 0.04)',
              border: '1px solid rgba(255, 255, 255, 0.08)',
              borderRadius: '6px',
              color: 'var(--ink-0)',
              fontSize: '13px',
              fontWeight: '500',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '8px',
              cursor: 'pointer',
              transition: 'all 0.15s ease',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.borderColor = 'rgba(245, 165, 36, 0.4)';
              e.currentTarget.style.background = 'rgba(255, 255, 255, 0.06)';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.borderColor = 'rgba(255, 255, 255, 0.08)';
              e.currentTarget.style.background = 'rgba(255, 255, 255, 0.04)';
            }}
          >
            <Maximize2 size={14} />
            Reset View
          </button>
        </div>

        {/* Selected Node Info */}
        <div style={{ flex: 1, overflow: 'auto', padding: '20px' }} className="custom-scrollbar">
          {selectedNode ? (
            <div>
              <label style={{ display: 'block', fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '12px', letterSpacing: '0.06em' }}>
                SELECTED NODE
              </label>
              <div style={{
                padding: '16px',
                background: 'rgba(18, 24, 32, 0.85)',
                border: '1px solid rgba(255, 255, 255, 0.09)',
                borderRadius: '8px',
                boxShadow: '0 4px 20px rgba(0, 0, 0, 0.35)',
              }}>
                <div className="mono" style={{ fontSize: '13px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '12px', wordBreak: 'break-all' }}>
                  {selectedNode.label}
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', fontSize: '12px' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <span style={{ color: 'var(--ink-3)' }}>Type:</span>
                    <span style={{ color: 'var(--ink-0)', textTransform: 'capitalize', fontWeight: '500' }}>
                      {selectedNode.id === '1' ? 'Suspect Wallet' : selectedNode.type === 'vasp' ? 'VASP / Exchange' : selectedNode.type}
                    </span>
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <span style={{ color: 'var(--ink-3)' }}>Risk Score:</span>
                    <span style={{
                      fontWeight: '700',
                      padding: '2px 8px',
                      borderRadius: '12px',
                      fontSize: '11px',
                      background: selectedNode.risk >= 80 ? 'rgba(255, 64, 80, 0.15)' : selectedNode.risk >= 60 ? 'rgba(255, 176, 32, 0.15)' : 'rgba(34, 211, 138, 0.15)',
                      color: selectedNode.risk >= 80 ? '#ff4050' : selectedNode.risk >= 60 ? '#ffb020' : '#22d38a',
                      border: `1px solid ${selectedNode.risk >= 80 ? 'rgba(255, 64, 80, 0.3)' : selectedNode.risk >= 60 ? 'rgba(255, 176, 32, 0.3)' : 'rgba(34, 211, 138, 0.3)'}`,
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
              <Network size={32} style={{ marginBottom: '12px', opacity: 0.4 }} />
              <div style={{ fontSize: '13px' }}>
                Click on a node to view details
              </div>
            </div>
          )}

          {/* Legend */}
          <div style={{ marginTop: '24px' }}>
            <label style={{ display: 'block', fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '12px', letterSpacing: '0.06em' }}>
              LEGEND
            </label>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <div style={{
                  width: '18px',
                  height: '18px',
                  borderRadius: '50%',
                  background: 'radial-gradient(circle at 35% 35%, #6ff5b8 0%, #22d38a 50%, #0d7a42 100%)',
                  boxShadow: '0 0 12px rgba(34, 211, 138, 0.6)',
                  flexShrink: 0,
                }} />
                <span style={{ fontSize: '12px', color: 'var(--ink-1)' }}>VASP / Exchange</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <div style={{
                  width: '18px',
                  height: '18px',
                  borderRadius: '50%',
                  background: 'radial-gradient(circle at 35% 35%, #ffe066 0%, #ffb020 50%, #8b5c0a 100%)',
                  boxShadow: '0 0 12px rgba(255, 176, 32, 0.6)',
                  flexShrink: 0,
                }} />
                <span style={{ fontSize: '12px', color: 'var(--ink-1)' }}>Wallet</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <div style={{
                  width: '18px',
                  height: '18px',
                  borderRadius: '50%',
                  background: 'radial-gradient(circle at 35% 35%, #ff9ca5 0%, #ff4050 50%, #a01525 100%)',
                  boxShadow: '0 0 12px rgba(255, 64, 80, 0.6)',
                  flexShrink: 0,
                }} />
                <span style={{ fontSize: '12px', color: 'var(--ink-1)' }}>Mixer / High Risk</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <div style={{
                  width: '18px',
                  height: '18px',
                  borderRadius: '50%',
                  background: 'radial-gradient(circle at 35% 35%, #ffe566 0%, #ffaa00 50%, #a06800 100%)',
                  boxShadow: '0 0 12px rgba(255, 170, 0, 0.7)',
                  outline: '1.5px dashed #ffe566',
                  outlineOffset: '2px',
                  flexShrink: 0,
                }} />
                <span style={{ fontSize: '12px', color: 'var(--ink-1)' }}>Suspect / Target</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Main Canvas Area */}
      <div style={{ flex: 1, position: 'relative', background: '#0c1424' }}>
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
          padding: '14px 18px',
          background: 'rgba(13, 17, 23, 0.88)',
          border: '1px solid rgba(255, 255, 255, 0.08)',
          borderRadius: '10px',
          backdropFilter: 'blur(16px)',
          boxShadow: '0 8px 32px rgba(0, 0, 0, 0.5)',
        }}>
          <div style={{ fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '10px', letterSpacing: '0.06em' }}>
            NETWORK STATS
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px', fontSize: '12px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: '20px' }}>
              <span style={{ color: 'var(--ink-2)' }}>Nodes:</span>
              <span style={{ color: 'var(--ink-0)', fontWeight: '600' }}>{nodes.length}</span>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: '20px' }}>
              <span style={{ color: 'var(--ink-2)' }}>Edges:</span>
              <span style={{ color: 'var(--ink-0)', fontWeight: '600' }}>{edges.length}</span>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: '20px' }}>
              <span style={{ color: 'var(--ink-2)' }}>High Risk:</span>
              <span style={{ color: '#ff4050', fontWeight: '600' }}>
                {nodes.filter(n => n.risk >= 70).length}
              </span>
            </div>
          </div>
        </div>

        {/* Minimap Widget */}
        {minimapState === 'minimized' ? (
          <button
            onClick={() => setMinimapState('normal')}
            style={{
              position: 'absolute',
              bottom: '16px',
              left: '16px',
              padding: '8px 14px',
              borderRadius: '8px',
              background: 'rgba(13, 17, 23, 0.92)',
              border: '1px solid rgba(255, 255, 255, 0.12)',
              boxShadow: '0 6px 20px rgba(0, 0, 0, 0.45)',
              backdropFilter: 'blur(12px)',
              color: 'var(--ink-1)',
              fontSize: '12px',
              fontWeight: '600',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
              cursor: 'pointer',
              transition: 'all 0.15s ease',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.borderColor = 'rgba(34, 211, 138, 0.4)';
              e.currentTarget.style.color = '#ffffff';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.borderColor = 'rgba(255, 255, 255, 0.12)';
              e.currentTarget.style.color = 'var(--ink-1)';
            }}
          >
            <Compass size={14} color="#22d38a" />
            <span>Show Minimap</span>
            <ChevronUp size={14} />
          </button>
        ) : (
          <div style={{
            position: 'absolute',
            bottom: '16px',
            left: '16px',
            width: minimapState === 'expanded' ? '300px' : '200px',
            borderRadius: '10px',
            overflow: 'hidden',
            background: 'rgba(8, 14, 26, 0.94)',
            border: '1px solid rgba(255, 255, 255, 0.12)',
            boxShadow: '0 8px 30px rgba(0, 0, 0, 0.6)',
            backdropFilter: 'blur(14px)',
            transition: 'width 0.2s ease, height 0.2s ease',
          }}>
            {/* Minimap Header Controls */}
            <div style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              padding: '6px 10px',
              background: 'rgba(13, 17, 23, 0.85)',
              borderBottom: '1px solid rgba(255, 255, 255, 0.08)',
            }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '10.5px', fontWeight: '600', color: 'var(--ink-2)', letterSpacing: '0.05em' }}>
                <Compass size={12} color="#22d38a" />
                <span>MINIMAP</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                {/* Reset View */}
                <button
                  onClick={() => { setZoom(1); setPan({ x: 0, y: 0 }); }}
                  title="Reset View"
                  style={{
                    background: 'transparent',
                    border: 'none',
                    color: 'var(--ink-3)',
                    cursor: 'pointer',
                    padding: '3px',
                    borderRadius: '4px',
                    display: 'flex',
                    alignItems: 'center',
                  }}
                  onMouseEnter={(e) => { e.currentTarget.style.color = '#ffffff'; e.currentTarget.style.background = 'rgba(255, 255, 255, 0.08)'; }}
                  onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--ink-3)'; e.currentTarget.style.background = 'transparent'; }}
                >
                  <RotateCcw size={12} />
                </button>
                {/* Expand / Shrink */}
                <button
                  onClick={() => setMinimapState(s => s === 'expanded' ? 'normal' : 'expanded')}
                  title={minimapState === 'expanded' ? 'Shrink' : 'Expand'}
                  style={{
                    background: 'transparent',
                    border: 'none',
                    color: 'var(--ink-3)',
                    cursor: 'pointer',
                    padding: '3px',
                    borderRadius: '4px',
                    display: 'flex',
                    alignItems: 'center',
                  }}
                  onMouseEnter={(e) => { e.currentTarget.style.color = '#ffffff'; e.currentTarget.style.background = 'rgba(255, 255, 255, 0.08)'; }}
                  onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--ink-3)'; e.currentTarget.style.background = 'transparent'; }}
                >
                  {minimapState === 'expanded' ? <Minimize2 size={12} /> : <Maximize2 size={12} />}
                </button>
                {/* Minimize */}
                <button
                  onClick={() => setMinimapState('minimized')}
                  title="Minimize"
                  style={{
                    background: 'transparent',
                    border: 'none',
                    color: 'var(--ink-3)',
                    cursor: 'pointer',
                    padding: '3px',
                    borderRadius: '4px',
                    display: 'flex',
                    alignItems: 'center',
                  }}
                  onMouseEnter={(e) => { e.currentTarget.style.color = '#ffffff'; e.currentTarget.style.background = 'rgba(255, 255, 255, 0.08)'; }}
                  onMouseLeave={(e) => { e.currentTarget.style.color = 'var(--ink-3)'; e.currentTarget.style.background = 'transparent'; }}
                >
                  <Minus size={12} />
                </button>
              </div>
            </div>

            <canvas
              ref={minimapRef}
              width={minimapState === 'expanded' ? 300 : 200}
              height={minimapState === 'expanded' ? 190 : 125}
              style={{
                width: '100%',
                height: minimapState === 'expanded' ? '190px' : '125px',
                display: 'block',
                cursor: 'grab',
              }}
              onMouseDown={(e) => {
                isMinimapDraggingRef.current = true;
                handleMinimapPointer(e);
              }}
              onMouseMove={(e) => {
                if (isMinimapDraggingRef.current) {
                  handleMinimapPointer(e);
                }
              }}
              onMouseUp={() => {
                isMinimapDraggingRef.current = false;
              }}
              onMouseLeave={() => {
                isMinimapDraggingRef.current = false;
              }}
            />
          </div>
        )}
      </div>
    </main>
  );
}
