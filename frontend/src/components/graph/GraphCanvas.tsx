'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { formatVaspEntity } from '@/lib/entityLabels';
import {
  forceSimulation,
  forceLink,
  forceManyBody,
  forceCollide,
  forceRadial,
  type SimulationNodeDatum,
  type SimulationLinkDatum,
} from 'd3';

export interface GraphNodeData {
  address?: string;
  type?: 'suspect' | 'vasp' | 'mixer' | 'sanctioned' | 'intermediary' | 'unknown';
  balance?: number;
  risk?: number;
  confidence?: number;
  label?: string;
  entityName?: string;
  sanctionType?: string;
  isSanctioned?: boolean;
  onPath?: boolean;
  totalFlow?: number;
  vaspType?: string;
}
export interface GraphNode { id: string; position: { x: number; y: number }; data: GraphNodeData; }
export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  color?: string;
  onPath?: boolean;
  outsideWindow?: boolean;
  txCount?: number;
  totalValue?: number;
  asset?: string;
  direction?: 'outgoing' | 'incoming' | 'peer';
  hasReverse?: boolean;
}
export interface PathMeta {
  pathOrder: string[]; // chronological oldest -> newest
  vaspName?: string;
  vaspType?: string;
  vaspAddress?: string;
  direction?: 'incoming' | 'outgoing';
  hops?: number;
  totalValue?: number;
  asset?: string;
  date?: string | null;
  outsideWindow?: boolean;
  timeframeLabel?: string;
  isFirstIncoming?: boolean;
}
export type GraphLayout = 'force' | 'radial';

interface Props {
  nodes: GraphNode[];
  edges: GraphEdge[];
  layout?: GraphLayout;
  showLabels?: boolean;
  pathMeta?: PathMeta | null;
  onNodeClick?: (node: GraphNode | null) => void;
  onPathModeChange?: (inPath: boolean, visibleNodeCount: number) => void;
}

const COLORS: Record<string, string> = {
  suspect: '#f5a524',
  suspect_sanctioned: '#f5a524',
  vasp: '#22d38a',
  mixer: '#ef4444',
  sanctioned: '#ef4444',
  intermediary: '#5b6673',
  unknown: '#5b6673',
};

const EDGE_COLORS = {
  outgoing: '#f5a524',
  incoming: '#5b8def',
  attribution: '#22d38a',
  quiet: '#64748b',
  peer: '#8b98a5',
};

// Base radii relative to normal wallet = 0.80:
// Threat/Mixer = 1.4x normal (1.12), VASP = 1.6x normal (1.28), Target = largest (1.72).
const NORMAL_BASE = 0.80;
const BASE_WIDTH: Record<string, number> = {
  suspect: 1.72,
  suspect_sanctioned: 1.76,
  vasp: NORMAL_BASE * 1.6,       // 1.28
  mixer: NORMAL_BASE * 1.4,      // 1.12
  sanctioned: NORMAL_BASE * 1.4, // 1.12
  intermediary: NORMAL_BASE,     // 0.80
  unknown: NORMAL_BASE,          // 0.80
};

function typeOf(node: GraphNode) { return node.data?.type || 'unknown'; }

function isThreatType(t: string) { return t === 'sanctioned' || t === 'mixer'; }
function isVaspType(t: string) { return t === 'vasp'; }
function isKeyCategory(t: string) { return t === 'suspect' || isThreatType(t) || isVaspType(t); }

function shapeKeyOf(node: GraphNode): string {
  const t = typeOf(node);
  if (t === 'suspect' && node.data?.isSanctioned) return 'suspect_sanctioned';
  return t;
}

function labelOf(node: GraphNode) {
  if (node.data?.label) return node.data.label;
  const addr = node.data?.address;
  if (addr && addr.length > 12) return `${addr.slice(0, 6)}…${addr.slice(-4)}`;
  return addr || node.id;
}

function trunc(label: string) {
  return label.length > 13 ? `${label.slice(0, 6)}…${label.slice(-4)}` : label;
}

function shortPrefix(addr?: string): string {
  const s = (addr || '').trim();
  if (!s) return '';
  return s.length > 6 ? `${s.slice(0, 6)}…` : s;
}

function shortEntityLabel(node: GraphNode): string {
  const t = typeOf(node);
  const raw = (node.data?.entityName || node.data?.label || '').trim();
  if (t === 'vasp') {
    return formatVaspEntity({
      vaspName: raw,
      vaspType: node.data?.vaspType,
      address: node.data?.address,
    }).title;
  }
  if (t === 'suspect') {
    if (!raw) return 'Target';
    if (/lazarus/i.test(raw)) return 'Lazarus (Target)';
    return raw.length > 18 ? `${raw.slice(0, 16)}…` : raw;
  }
  if (isThreatType(t)) {
    if (/euler finance exploiter/i.test(raw)) return 'Euler Exploiter';
    if (/lazarus group/i.test(raw)) return 'Lazarus';
    if (/tornado cash/i.test(raw)) return 'Tornado Cash';
    return raw.length > 18 ? `${raw.slice(0, 16)}…` : (raw || trunc(labelOf(node)));
  }
  return trunc(labelOf(node));
}

// Gentle log(totalFlow) scaling within each category, strictly capped so
// a normal wallet never outgrows a VASP and nothing outgrows the target.
function computedNodeWidth(node: GraphNode, sizeFactor: number, isPathMode: boolean): number {
  const t = typeOf(node);
  const sk = shapeKeyOf(node);
  const base = BASE_WIDTH[sk] ?? NORMAL_BASE;
  const flow = Math.max(0, node.data?.totalFlow ?? 0);
  const logBoost = Math.log10(1 + flow);

  let mult = 1.0;
  if (t === 'suspect') {
    mult = 1.0;
  } else if (t === 'vasp') {
    mult = 1 + Math.min(0.14, logBoost * 0.035);
  } else if (isThreatType(t)) {
    mult = 1 + Math.min(0.16, logBoost * 0.04);
  } else {
    // Hard cap: normal wallet max = 0.80 * 1.32 = 1.056 (< threat 1.12 and < vasp 1.28)
    mult = 1 + Math.min(0.32, logBoost * 0.065);
  }

  if (isPathMode) {
    return base * (t === 'suspect' ? 1.48 : 1.55);
  }
  if (t === 'suspect') return base * 1.12;
  if (isThreatType(t) || t === 'vasp') {
    // Keep threats and VASPs prominent even in 247-node hubs
    return base * mult * Math.max(0.84, sizeFactor + 0.12);
  }
  return base * mult * sizeFactor;
}

function hexA(hex: string, alpha: number) {
  const r = parseInt(hex.slice(1, 3), 16), g = parseInt(hex.slice(3, 5), 16), b = parseInt(hex.slice(5, 7), 16);
  return `rgba(${r},${g},${b},${alpha})`;
}

function shade(hex: string, amount: number) {
  const r = parseInt(hex.slice(1, 3), 16);
  const g = parseInt(hex.slice(3, 5), 16);
  const b = parseInt(hex.slice(5, 7), 16);
  const mix = (c: number) => Math.round(amount >= 0 ? c + (255 - c) * amount : c * (1 + amount));
  return `rgb(${mix(r)},${mix(g)},${mix(b)})`;
}

function roundRectPath(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function makeTexture(draw: (ctx: CanvasRenderingContext2D) => void, w = 256, h = 256) {
  const canvas = document.createElement('canvas');
  canvas.width = w; canvas.height = h;
  const ctx = canvas.getContext('2d')!;
  draw(ctx);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  return texture;
}

// B1: Return to glossy shaded spheres coloured by category, with soft glow on
// threats/VASPs, crimson ring + '!' badge on sanctioned target, muted slate on
// normal wallets (no glow).
function drawSphereShape(ctx: CanvasRenderingContext2D, shapeKey: string, active: boolean) {
  const cx = 128, cy = 128;
  const color = COLORS[shapeKey] ?? COLORS.unknown;
  const isNormal = shapeKey === 'intermediary' || shapeKey === 'unknown';
  const isTarget = shapeKey === 'suspect' || shapeKey === 'suspect_sanctioned';
  const isSanctionedTarget = shapeKey === 'suspect_sanctioned';
  const isThreat = shapeKey === 'sanctioned' || shapeKey === 'mixer';
  const isVasp = shapeKey === 'vasp';
  const r = isSanctionedTarget ? 78 : 82;

  // Soft radial glow behind Threats, VASPs, and Target (NO glow on normal wallets)
  if (isThreat || isVasp || isTarget) {
    const glowColor = isSanctionedTarget ? '#ef4444' : color;
    const glowRadius = isSanctionedTarget ? r + 42 : r + 38;
    const glowAlpha = active ? 0.50 : (isTarget ? 0.32 : 0.38);
    const glow = ctx.createRadialGradient(cx, cy, r * 0.6, cx, cy, glowRadius);
    glow.addColorStop(0, hexA(glowColor, glowAlpha));
    glow.addColorStop(0.55, hexA(glowColor, glowAlpha * 0.42));
    glow.addColorStop(1, hexA(glowColor, 0));
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(cx, cy, glowRadius, 0, Math.PI * 2);
    ctx.fill();
  }

  // Contact shadow — grounds the glossy orb
  const shY = cy + r * 0.88;
  const shadow = ctx.createRadialGradient(cx, shY, 0, cx, shY, 60);
  shadow.addColorStop(0, isNormal ? 'rgba(0,0,0,0.45)' : 'rgba(0,0,0,0.68)');
  shadow.addColorStop(0.55, isNormal ? 'rgba(0,0,0,0.18)' : 'rgba(0,0,0,0.28)');
  shadow.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.save();
  ctx.translate(cx, shY);
  ctx.scale(1, 0.3);
  ctx.translate(-cx, -shY);
  ctx.fillStyle = shadow;
  ctx.beginPath();
  ctx.arc(cx, shY, 60, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();

  // Lit glossy sphere body — key light from top-left, falloff to lower-right
  const body = ctx.createRadialGradient(
    cx - r * 0.4, cy - r * 0.45, r * 0.08,
    cx - r * 0.08, cy - r * 0.05, r * 1.18
  );
  body.addColorStop(0, shade(color, isNormal ? 0.42 : 0.68));
  body.addColorStop(0.28, shade(color, isNormal ? 0.16 : 0.28));
  body.addColorStop(0.58, color);
  body.addColorStop(0.86, shade(color, -0.32));
  body.addColorStop(1, shade(color, -0.54));
  ctx.fillStyle = body;
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.fill();

  // Specular highlight — glossy spot
  const specX = cx - r * 0.4, specY = cy - r * 0.46;
  const spec = ctx.createRadialGradient(specX, specY, 1, specX, specY, r * 0.42);
  spec.addColorStop(0, `rgba(255,255,255,${active ? 0.92 : isNormal ? 0.36 : 0.76})`);
  spec.addColorStop(0.35, `rgba(255,255,255,${isNormal ? 0.08 : 0.18})`);
  spec.addColorStop(1, 'rgba(255,255,255,0)');
  ctx.fillStyle = spec;
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.fill();

  // Rim bounce light along lower-right edge
  ctx.save();
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.clip();
  const rimX = cx + r * 0.5, rimY = cy + r * 0.55;
  const rim = ctx.createRadialGradient(rimX, rimY, r * 0.45, rimX, rimY, r * 0.85);
  rim.addColorStop(0, 'rgba(255,255,255,0)');
  rim.addColorStop(1, `rgba(255,255,255,${isNormal ? 0.12 : 0.24})`);
  ctx.fillStyle = rim;
  ctx.fillRect(cx - r, cy - r, r * 2, r * 2);
  ctx.restore();

  // Crisp silhouette edge
  ctx.strokeStyle = active ? 'rgba(255,255,255,0.85)' : 'rgba(0,0,0,0.38)';
  ctx.lineWidth = active ? 3.5 : 2;
  ctx.beginPath();
  ctx.arc(cx, cy, r - 1, 0, Math.PI * 2);
  ctx.stroke();

  // Sanctioned Target: crimson outer ring + top-right '!' badge
  if (isSanctionedTarget) {
    ctx.strokeStyle = '#ef4444';
    ctx.lineWidth = 7;
    ctx.beginPath();
    ctx.arc(cx, cy, r + 13, 0, Math.PI * 2);
    ctx.stroke();

    ctx.strokeStyle = 'rgba(239, 68, 68, 0.42)';
    ctx.lineWidth = 3.5;
    ctx.beginPath();
    ctx.arc(cx, cy, r + 22, 0, Math.PI * 2);
    ctx.stroke();

    const bx = cx + r * 0.72, by = cy - r * 0.72, br = 22;
    ctx.save();
    ctx.translate(bx, by);
    ctx.beginPath();
    ctx.arc(0, 0, br, 0, Math.PI * 2);
    ctx.fillStyle = '#ef4444';
    ctx.fill();
    ctx.strokeStyle = '#ffffff';
    ctx.lineWidth = 3.5;
    ctx.stroke();
    ctx.fillStyle = '#ffffff';
    ctx.font = '800 28px sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText('!', 0, 1);
    ctx.restore();
  } else if (active || isTarget) {
    ctx.strokeStyle = active ? '#ffffff' : hexA(color, 0.9);
    ctx.lineWidth = active ? 4.5 : 3.5;
    ctx.beginPath();
    ctx.arc(cx, cy, r + (active ? 10 : 7), 0, Math.PI * 2);
    ctx.stroke();
  }

  // Inner icons (Bank on VASP, Swirl on Mixer, '!' on Sanctioned Threat, Wallet on Target)
  if (!isNormal) {
    ctx.save();
    ctx.translate(cx, cy);
    ctx.scale(2.05, 2.05);
    ctx.shadowColor = 'rgba(0,0,0,0.48)';
    ctx.shadowBlur = 5;
    ctx.shadowOffsetY = 2;
    ctx.fillStyle = '#ffffff';
    ctx.strokeStyle = '#ffffff';
    ctx.lineWidth = 2.1;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';

    if (isVasp) {
      // Bank icon
      ctx.beginPath();
      ctx.moveTo(-16, -4);
      ctx.lineTo(0, -18);
      ctx.lineTo(16, -4);
      ctx.closePath();
      ctx.fill();
      ctx.fillRect(-17, -3, 34, 3);
      ctx.fillRect(-18, 12, 36, 4);
      [-12, -2, 8].forEach(colX => { ctx.fillRect(colX, 1, 4, 10); });
    } else if (shapeKey === 'mixer') {
      // Swirl icon
      for (let i = 0; i < 3; i++) {
        ctx.beginPath();
        const startAngle = (i * 2 * Math.PI) / 3;
        for (let t = 0; t <= 1; t += 0.1) {
          const rad = 15 * (0.2 + 0.65 * t);
          const angle = startAngle + t * Math.PI * 1.25;
          const px = rad * Math.cos(angle);
          const py = rad * Math.sin(angle);
          if (t === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        }
        ctx.stroke();
      }
    } else if (shapeKey === 'sanctioned') {
      ctx.font = '800 32px sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText('!', 0, 1);
    } else {
      // Target wallet icon
      const w = 22, h = 16;
      ctx.beginPath();
      roundRectPath(ctx, -w / 2, -h / 2, w, h, 3);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(-w / 2, -3);
      ctx.lineTo(1, -3);
      ctx.stroke();
      ctx.beginPath();
      roundRectPath(ctx, w / 2 - 8, -4, 8, 8, 2);
      ctx.fillStyle = 'rgba(0, 0, 0, 0.35)';
      ctx.fill();
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(w / 2 - 4, 0, 1.4, 0, Math.PI * 2);
      ctx.fillStyle = '#ffffff';
      ctx.fill();
    }
    ctx.restore();
  }
}

let shapeCache: Record<string, [THREE.Texture, THREE.Texture]> | null = null;
function shapeTextures() {
  if (!shapeCache) {
    shapeCache = {};
    for (const key of Object.keys(COLORS)) {
      const draw2x = (active: boolean) => (ctx: CanvasRenderingContext2D) => {
        ctx.scale(2, 2);
        drawSphereShape(ctx, key, active);
      };
      shapeCache[key] = [
        makeTexture(draw2x(false), 512, 512),
        makeTexture(draw2x(true), 512, 512),
      ];
    }
  }
  return shapeCache;
}

let ringCache: Record<string, THREE.Texture> = {};
function ringTexture(shapeKey: string) {
  if (!ringCache[shapeKey]) {
    ringCache[shapeKey] = makeTexture(ctx => {
      const color = shapeKey === 'suspect_sanctioned' ? '#ef4444' : (COLORS[shapeKey] ?? COLORS.unknown);
      ctx.strokeStyle = hexA(color, 0.92);
      ctx.lineWidth = 6;
      ctx.beginPath(); ctx.arc(128, 128, 110, 0, Math.PI * 2); ctx.stroke();
    });
  }
  return ringCache[shapeKey];
}

// B2: Radial layout with category priority — Threats & VASPs on an evenly-spaced
// INNER ring well outside the target's core, normal wallets on outer rings sorted
// by total flow descending (biggest flows closest).
function radialPriorityPositions(nodes: GraphNode[]): Map<string, THREE.Vector3> {
  const positions = new Map<string, THREE.Vector3>();
  if (nodes.length === 0) return positions;

  const root = nodes.find(n => typeOf(n) === 'suspect') ?? nodes[0];
  positions.set(root.id, new THREE.Vector3(0, 0, 0.08));

  const innerEntities: GraphNode[] = [];
  const normalWallets: GraphNode[] = [];
  for (const n of nodes) {
    if (n.id === root.id) continue;
    const t = typeOf(n);
    if (isThreatType(t) || isVaspType(t)) {
      innerEntities.push(n);
    } else {
      normalWallets.push(n);
    }
  }

  // Put VASPs first (so Binance lands at a prominent clear angle like right/upper-right),
  // followed by unique named threats (e.g. Euler Exploiter) then remaining threats.
  innerEntities.sort((a, b) => {
    const score = (n: GraphNode) => {
      const t = typeOf(n);
      if (t === 'vasp') return 0;
      const nm = (n.data?.entityName || '').toLowerCase();
      if (nm && !nm.includes('lazarus')) return 1;
      return 2;
    };
    const diff = score(a) - score(b);
    if (diff !== 0) return diff;
    return (b.data?.totalFlow ?? 0) - (a.data?.totalFlow ?? 0);
  });

  // Inner ring: evenly spaced around 2π with comfortable clearance from target
  const innerCount = innerEntities.length;
  const innerRadius = innerCount > 0
    ? Math.max(3.8, (innerCount * 2.1) / (2 * Math.PI))
    : 0;
  innerEntities.forEach((n, i) => {
    // Start at -π/8 so VASP sits clearly at bottom-right / right, never vertical-stacked
    const angle = (i / innerCount) * Math.PI * 2 - Math.PI / 8;
    positions.set(n.id, new THREE.Vector3(
      Math.cos(angle) * innerRadius,
      Math.sin(angle) * innerRadius,
      0.04
    ));
  });

  // Outer rings: normal wallets sorted by total flow descending (biggest flows closest)
  normalWallets.sort((a, b) => (b.data?.totalFlow ?? 0) - (a.data?.totalFlow ?? 0));

  const RING_ARC = normalWallets.length > 120 ? 1.48 : 1.75;
  const RING_GAP = normalWallets.length > 120 ? 1.62 : 1.95;
  let radius = innerRadius > 0 ? innerRadius + 2.6 : 3.6;
  let idx = 0;
  let ringIdx = 0;
  while (idx < normalWallets.length) {
    const remaining = normalWallets.length - idx;
    const capacity = Math.min(
      remaining,
      Math.max(10, Math.floor((2 * Math.PI * radius) / RING_ARC))
    );
    const phaseOffset = ringIdx * 0.45 + 0.18;
    for (let k = 0; k < capacity; k++) {
      const n = normalWallets[idx + k];
      const angle = (k / capacity) * Math.PI * 2 + phaseOffset;
      positions.set(n.id, new THREE.Vector3(
        Math.cos(angle) * radius,
        Math.sin(angle) * radius,
        -0.06 - (ringIdx % 3) * 0.03
      ));
    }
    idx += capacity;
    radius += RING_GAP;
    ringIdx++;
  }

  return positions;
}

interface ForceSimNode extends SimulationNodeDatum {
  id: string;
  isRoot: boolean;
  isImportant: boolean;
  targetRadius: number;
  collideR: number;
}
interface ForceSimLink extends SimulationLinkDatum<ForceSimNode> {
  source: string | ForceSimNode;
  target: string | ForceSimNode;
  dist: number;
  strength: number;
}

// B2: d3-force layout with category-based link distances & radial bias —
// important nodes (Threats/VASPs) closer to center, normal wallets farther sorted by flow.
function forcePriorityPositions(nodes: GraphNode[], edges: GraphEdge[]): Map<string, THREE.Vector3> {
  const positions = new Map<string, THREE.Vector3>();
  if (nodes.length === 0) return positions;

  const root = nodes.find(n => typeOf(n) === 'suspect') ?? nodes[0];
  const nodeById = new Map(nodes.map(n => [n.id, n]));
  const normalFlows = nodes
    .filter(n => n.id !== root.id && !isKeyCategory(typeOf(n)))
    .map(n => n.data?.totalFlow ?? 0)
    .sort((a, b) => b - a);
  const maxLogFlow = Math.max(1, Math.log10(1 + (normalFlows[0] ?? 1)));

  const importantNodes = nodes.filter(n => n.id !== root.id && isKeyCategory(typeOf(n)));
  const importantIdx = new Map(importantNodes.map((n, i) => [n.id, i]));
  const goldenAngle = Math.PI * (3 - Math.sqrt(5));
  const outerBaseR = nodes.length > 100 ? 8.2 : 6.6;
  const outerSpread = nodes.length > 100 ? 5.6 : 2.8;
  const innerTargetR = nodes.length > 100 ? 5.0 : 4.2;

  const simNodes: ForceSimNode[] = nodes.map((n, idx) => {
    const isRoot = n.id === root.id;
    const t = typeOf(n);
    const isImportant = !isRoot && isKeyCategory(t);
    if (isRoot) {
      return { id: n.id, isRoot: true, isImportant: true, targetRadius: 0, collideR: 2.0, x: 0, y: 0, fx: 0, fy: 0 };
    }
    if (isImportant) {
      const k = importantIdx.get(n.id) ?? 0;
      const angle = (k / Math.max(1, importantNodes.length)) * Math.PI * 2 - Math.PI / 8;
      return {
        id: n.id,
        isRoot: false,
        isImportant: true,
        targetRadius: innerTargetR,
        collideR: t === 'vasp' ? 1.85 : 1.72,
        x: Math.cos(angle) * innerTargetR,
        y: Math.sin(angle) * innerTargetR,
      };
    }
    const flow = Math.max(0, n.data?.totalFlow ?? 0);
    const normFlow = Math.log10(1 + flow) / maxLogFlow; // 0..1 (1 = biggest flow)
    const targetRadius = outerBaseR + (1 - normFlow) * outerSpread;
    const angle = idx * goldenAngle;
    return {
      id: n.id,
      isRoot: false,
      isImportant: false,
      targetRadius,
      collideR: nodes.length > 150 ? 0.72 : 0.96,
      x: Math.cos(angle) * targetRadius,
      y: Math.sin(angle) * targetRadius,
    };
  });

  const idSet = new Set(simNodes.map(n => n.id));
  const simLinks: ForceSimLink[] = edges
    .filter(e => idSet.has(e.source) && idSet.has(e.target) && e.source !== e.target)
    .map(e => {
      const sNode = nodeById.get(e.source);
      const tNode = nodeById.get(e.target);
      const other = e.source === root.id ? tNode : sNode;
      const otherImp = other ? isKeyCategory(typeOf(other)) : false;
      const flow = Math.max(0, e.totalValue ?? 0);
      const normFlow = Math.log10(1 + flow) / maxLogFlow;
      const dist = otherImp ? innerTargetR : (outerBaseR + (1 - normFlow) * outerSpread);
      return {
        source: e.source,
        target: e.target,
        dist,
        strength: otherImp ? 0.85 : 0.35,
      };
    });

  const chargeStrength = nodes.length > 150 ? -5.8 : -9.0;
  const sim = forceSimulation<ForceSimNode>(simNodes)
    .force(
      'link',
      forceLink<ForceSimNode, ForceSimLink>(simLinks)
        .id(d => d.id)
        .distance(l => l.dist)
        .strength(l => l.strength)
    )
    .force('charge', forceManyBody<ForceSimNode>().strength(chargeStrength).distanceMax(22))
    .force('radial', forceRadial<ForceSimNode>(d => d.targetRadius, 0, 0).strength(d => (d.isRoot ? 0 : d.isImportant ? 0.85 : 0.42)))
    .force('collide', forceCollide<ForceSimNode>(d => d.collideR).iterations(3))
    .stop();

  const ticks = Math.min(180, Math.max(95, Math.round(18000 / Math.max(nodes.length, 40))));
  for (let i = 0; i < ticks; i++) sim.tick();

  simNodes.forEach((n, i) => {
    const x = Number.isFinite(n.x) ? (n.x as number) : 0;
    const y = Number.isFinite(n.y) ? (n.y as number) : 0;
    const z = n.isRoot ? 0.08 : n.isImportant ? 0.04 : -0.06 - (i % 3) * 0.02;
    positions.set(n.id, new THREE.Vector3(x, y, z));
  });
  return positions;
}

// B6: Horizontal left -> right centered layout for Path View (oldest on left -> newest on right)
function pathHorizontalPositions(nodes: GraphNode[], pathOrder: string[]): Map<string, THREE.Vector3> {
  const positions = new Map<string, THREE.Vector3>();
  const pathNodes = nodes.filter(n => n.data?.onPath);
  if (pathNodes.length === 0) return positions;

  const orderIdx = new Map(pathOrder.map((addr, i) => [addr.toLowerCase(), i]));
  const ordered = [...pathNodes].sort((a, b) => {
    const ia = orderIdx.get((a.data?.address || a.id).toLowerCase()) ?? 999;
    const ib = orderIdx.get((b.data?.address || b.id).toLowerCase()) ?? 999;
    return ia - ib;
  });

  const n = ordered.length;
  const gap = n <= 2 ? 7.6 : Math.min(5.2, 13.0 / (n - 1));
  const totalW = (n - 1) * gap;
  ordered.forEach((node, i) => {
    positions.set(node.id, new THREE.Vector3(-totalW / 2 + i * gap, 0.2, 0.05));
  });
  return positions;
}

interface GraphBounds { halfWidth: number; halfHeight: number; }
function nodeBounds(nodes: GraphNode[], layoutPositions: Map<string, THREE.Vector3>, margin = 1.6): GraphBounds {
  let maxX = 0, maxY = 0;
  for (const node of nodes) {
    const pos = layoutPositions.get(node.id);
    if (!pos) continue;
    const ax = Math.abs(pos.x), ay = Math.abs(pos.y);
    if (ax > maxX) maxX = ax;
    if (ay > maxY) maxY = ay;
  }
  return { halfWidth: Math.max(3.5, maxX + margin), halfHeight: Math.max(3.0, maxY + margin) };
}

function cameraDistanceFor(bounds: GraphBounds, aspect: number, padding = 1.16) {
  const vFov = (45 * Math.PI) / 180;
  const halfV = Math.tan(vFov / 2);
  const halfH = halfV * aspect;
  const distV = bounds.halfHeight / halfV;
  const distH = bounds.halfWidth / halfH;
  return Math.max(8, Math.max(distV, distH) * padding);
}

// Lightweight flat ribbon geometry in XY plane (~32 triangles per emphasized edge vs 220+ for TubeGeometry)
function buildRibbonGeometry(points: THREE.Vector3[], halfWidth: number): THREE.BufferGeometry {
  const n = points.length;
  const positions = new Float32Array(n * 2 * 3);
  const indices: number[] = [];

  for (let i = 0; i < n; i++) {
    const p = points[i];
    const prev = points[Math.max(0, i - 1)];
    const next = points[Math.min(n - 1, i + 1)];
    const tx = next.x - prev.x;
    const ty = next.y - prev.y;
    const len = Math.hypot(tx, ty) || 1;
    const nx = (-ty / len) * halfWidth;
    const ny = (tx / len) * halfWidth;

    const base = i * 6;
    positions[base] = p.x + nx;
    positions[base + 1] = p.y + ny;
    positions[base + 2] = p.z;
    positions[base + 3] = p.x - nx;
    positions[base + 4] = p.y - ny;
    positions[base + 5] = p.z;

    if (i < n - 1) {
      const a = i * 2;
      const b = a + 1;
      const c = a + 2;
      const d = a + 3;
      indices.push(a, b, c, b, d, c);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geo.setIndex(indices);
  return geo;
}

function computeTooltipCoords(
  px: number,
  py: number,
  rectW: number,
  rectH: number,
  tooltipW: number,
  tooltipH: number,
  avoidPoints: Array<{ x: number; y: number; weight?: number; radius?: number }> = []
) {
  const margin = 12;
  const offset = 22;

  const overlapPenalty = (left: number, top: number) => {
    let score = 0;
    for (const p of avoidPoints) {
      const pad = (p.radius ?? 18) + 14;
      if (
        p.x >= left - pad && p.x <= left + tooltipW + pad &&
        p.y >= top - pad && p.y <= top + tooltipH + pad
      ) {
        score += p.weight ?? 1;
      }
    }
    return score;
  };

  // Candidate placements: 4 close quadrants, 4 mid flanks, plus wider outer-ring
  // flanks and corner zones so hovering a hub target never covers any threat or VASP node.
  const candidates = [
    { left: px + offset, top: py + offset },
    { left: px - tooltipW - offset, top: py + offset },
    { left: px + offset, top: py - tooltipH - offset },
    { left: px - tooltipW - offset, top: py - tooltipH - offset },
    { left: px + 60, top: py - tooltipH / 2 },
    { left: px - tooltipW - 60, top: py - tooltipH / 2 },
    { left: px - tooltipW / 2, top: py - tooltipH - 52 },
    { left: px - tooltipW / 2, top: py + 52 },
    { left: px + 145, top: py - tooltipH - 40 },
    { left: px + 145, top: py + 40 },
    { left: px - tooltipW - 145, top: py - tooltipH - 40 },
    { left: px - tooltipW - 145, top: py + 40 },
    { left: px + 175, top: py - tooltipH / 2 },
    { left: px - tooltipW - 175, top: py - tooltipH / 2 },
    { left: px - tooltipW / 2, top: py - tooltipH - 145 },
    { left: px - tooltipW / 2, top: py + 145 },
    { left: rectW - tooltipW - margin, top: margin + 44 },
    { left: rectW - tooltipW - margin, top: rectH - tooltipH - margin - 12 },
    { left: margin, top: margin + 56 },
  ];

  const fits = (c: { left: number; top: number }) =>
    c.left >= margin &&
    c.top >= margin &&
    c.left + tooltipW <= rectW - margin &&
    c.top + tooltipH <= rectH - margin;

  const valid = candidates.filter(fits);
  const pool = valid.length > 0 ? valid : candidates;

  let best = pool[0];
  let bestPenalty = Infinity;
  let bestDist = Infinity;
  for (const c of pool) {
    const pen = overlapPenalty(c.left, c.top);
    const cx = c.left + tooltipW / 2;
    const cy = c.top + tooltipH / 2;
    const d = Math.hypot(cx - px, cy - py);
    if (pen < bestPenalty || (pen === bestPenalty && d < bestDist)) {
      bestPenalty = pen;
      bestDist = d;
      best = c;
    }
  }

  return {
    x: Math.max(margin, Math.min(best.left, rectW - tooltipW - margin)),
    y: Math.max(margin, Math.min(best.top, rectH - tooltipH - margin)),
  };
}

function distToSegmentSq(px: number, py: number, x1: number, y1: number, x2: number, y2: number): number {
  const dx = x2 - x1;
  const dy = y2 - y1;
  const lenSq = dx * dx + dy * dy;
  if (lenSq < 1e-6) return (px - x1) ** 2 + (py - y1) ** 2;
  let t = ((px - x1) * dx + (py - y1) * dy) / lenSq;
  t = Math.max(0, Math.min(1, t));
  const cx = x1 + t * dx;
  const cy = y1 + t * dy;
  return (px - cx) ** 2 + (py - cy) ** 2;
}

interface NodeEntry {
  node: GraphNode;
  type: string;
  shapeKey: string;
  width: number;
  base: THREE.Vector3;
  baseOpacity: number;
  shape: THREE.Sprite;
  pulse?: THREE.Sprite;
  active: boolean;
  onPath: boolean;
}

interface EdgeEntry {
  edge: GraphEdge;
  idx: number;
  source: string;
  target: string;
  directionColor: THREE.Color;
  quietColor: THREE.Color;
  emphasizedByDefault: boolean;
  onPath: boolean;
  outsideWindow: boolean;
  // Lightweight line used for quiet edges and dashed outsideWindow edges
  line?: THREE.Line;
  lineMaterial?: THREE.LineBasicMaterial | THREE.LineDashedMaterial;
  // Flat 2D ribbon strip (max 3px) used for emphasized solid edges
  ribbon?: THREE.Mesh;
  ribbonMaterial?: THREE.MeshBasicMaterial;
  // Arrowhead transform data for single InstancedMesh
  arrowPos: THREE.Vector3;
  arrowQuat: THREE.Quaternion;
  arrowScale: number;
  // Sampled points for fast 2D screen-space edge hover picking (no TubeGeometry colliders)
  samplePoints: THREE.Vector3[];
}

interface PermLabelSpec {
  nodeId: string;
  text: string;
  subText?: string;
  priority: number;
  tone: 'target' | 'vasp' | 'threat';
}

export default function GraphCanvas({
  nodes,
  edges,
  layout = 'radial',
  showLabels = true,
  pathMeta = null,
  onNodeClick,
  onPathModeChange,
}: Props) {
  const mountRef = useRef<HTMLDivElement>(null);
  const labelRefs = useRef<Record<string, HTMLDivElement | null>>({});
  const pathEdgeLabelRef = useRef<HTMLDivElement | null>(null);
  const [hoverNode, setHoverNode] = useState<{ node: GraphNode; x: number; y: number } | null>(null);
  const [hoverEdge, setHoverEdge] = useState<{ edge: GraphEdge; sourceLabel: string; targetLabel: string; x: number; y: number } | null>(null);
  const [pinnedId, setPinnedId] = useState<string | null>(null);

  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);
  const layoutPositionsRef = useRef<Map<string, THREE.Vector3>>(new Map());
  const stateRef = useRef({
    hoveredNode: null as string | null,
    hoveredEdge: null as string | null,
    pinnedNode: null as string | null,
  });
  const labelsRef = useRef(showLabels);
  const clickRef = useRef(onNodeClick);
  labelsRef.current = showLabels;
  clickRef.current = onNodeClick;

  const hasPath = useMemo(() => nodes.some(n => n.data?.onPath), [nodes]);
  const [pathMode, setPathMode] = useState(false);

  // If the current graph loses its path, exit path mode gracefully
  useEffect(() => {
    if (!hasPath && pathMode) setPathMode(false);
  }, [hasPath, pathMode]);

  // Clear pin when graph dataset changes
  useEffect(() => {
    stateRef.current.pinnedNode = null;
    setPinnedId(null);
  }, [nodes, edges, pathMode]);

  // Active subset: in Path mode render ONLY the path nodes & path edges horizontally
  const activeGraph = useMemo(() => {
    if (pathMode && hasPath) {
      const pNodes = nodes.filter(n => n.data?.onPath);
      const pIds = new Set(pNodes.map(n => n.id));
      const pEdges = edges.filter(e => e.onPath && pIds.has(e.source) && pIds.has(e.target));
      return { nodes: pNodes, edges: pEdges, isPath: true };
    }
    return { nodes, edges, isPath: false };
  }, [nodes, edges, pathMode, hasPath]);

  // Keep parent header synchronized with Path mode node count ("Path: 2 of 247 nodes")
  useEffect(() => {
    onPathModeChange?.(activeGraph.isPath, activeGraph.nodes.length);
  }, [activeGraph.isPath, activeGraph.nodes.length, onPathModeChange]);

  // B5 + Item 7: Permanent labels ONLY for Target, Threats, and VASPs (wallets only on hover).
  // Any entity name that appears more than once (e.g. 7 Lazarus threat nodes) is
  // disambiguated as "Entity · 0xXXXX…" so every node is individually identifiable.
  const { permanentLabels, displayLabelById } = useMemo(() => {
    const baseLabels = new Map<string, string>();
    const counts = new Map<string, number>();

    for (const n of activeGraph.nodes) {
      const t = typeOf(n);
      if (!isKeyCategory(t) && !activeGraph.isPath) continue;
      const base = shortEntityLabel(n);
      baseLabels.set(n.id, base);
      const key = base.toLowerCase();
      counts.set(key, (counts.get(key) ?? 0) + 1);
    }

    const specs: PermLabelSpec[] = [];
    const displayMap = new Map<string, string>();
    for (const n of activeGraph.nodes) {
      const t = typeOf(n);
      if (!isKeyCategory(t) && !activeGraph.isPath) continue;
      const base = baseLabels.get(n.id) ?? shortEntityLabel(n);
      const isRepeated = (counts.get(base.toLowerCase()) ?? 0) > 1;
      const addrPrefix = shortPrefix(n.data?.address || n.id);
      const text = isRepeated && addrPrefix ? `${base} · ${addrPrefix}` : base;
      displayMap.set(n.id, text);

      const priority = t === 'suspect'
        ? 1
        : t === 'vasp'
          ? 2
          : !isRepeated
            ? 3
            : 4;
      const tone: PermLabelSpec['tone'] = t === 'suspect'
        ? 'target'
        : t === 'vasp'
          ? 'vasp'
          : 'threat';
      specs.push({
        nodeId: n.id,
        text,
        subText: activeGraph.isPath ? trunc(n.data?.address || n.id) : undefined,
        priority,
        tone,
      });
    }
    specs.sort((a, b) => a.priority - b.priority);
    return { permanentLabels: specs, displayLabelById: displayMap };
  }, [activeGraph]);

  // B6 + Items 1, 5, 12: Path View edge label & truthful narrative caption (explicit UTC, non-breaking date)
  const pathBanner = useMemo(() => {
    if (!activeGraph.isPath) return null;
    const pEdge = activeGraph.edges[0];
    const dir = pathMeta?.direction ?? (pEdge?.direction === 'incoming' ? 'incoming' : 'outgoing');
    const val = pEdge?.totalValue ?? pathMeta?.totalValue ?? 0;
    const asset = pEdge?.asset || pathMeta?.asset || 'ETH';
    const dateStr = pathMeta?.date || null;
    const dateUtc = dateStr ? `${dateStr} UTC` : null;
    const flowKind = dir === 'incoming' ? 'exchange withdrawal' : 'deposit';

    const formattedVal = `${Number(val).toFixed(4)} ${asset}`;
    const edgeParts = [formattedVal];
    if (dateUtc) edgeParts.push(dateUtc);
    edgeParts.push(flowKind);
    const edgeLabel = edgeParts.join(' · ');

    const vaspEntity = formatVaspEntity({
      vaspName: pathMeta?.vaspName,
      vaspType: pathMeta?.vaspType,
      address: pathMeta?.vaspAddress,
    });
    const vaspDisplay = `${vaspEntity.title} (${vaspEntity.subtitle})`;

    const captionPrefix = dir === 'incoming'
      ? pathMeta?.isFirstIncoming
        ? `${vaspDisplay} provided first funding of ${formattedVal} to the target`
        : `${vaspDisplay} sent ${formattedVal} to the target`
      : `Target sent ${formattedVal} to ${vaspDisplay}`;
    const captionSuffix = dir === 'incoming' ? ' (exchange withdrawal).' : ' (deposit).';

    return {
      edgeLabel,
      captionPrefix,
      dateUtc,
      captionSuffix,
      outsideWindow: Boolean(pEdge?.outsideWindow || pathMeta?.outsideWindow),
      timeframeLabel: pathMeta?.timeframeLabel,
      dateStr,
    };
  }, [activeGraph, pathMeta]);

  useEffect(() => {
    const mount = mountRef.current;
    if (!mount) return;

    const { nodes: gNodes, edges: gEdges, isPath } = activeGraph;
    const scene = new THREE.Scene();
    const nodeCount = gNodes.length;

    const layoutPositions = isPath
      ? pathHorizontalPositions(gNodes, pathMeta?.pathOrder ?? [])
      : layout === 'radial'
        ? radialPriorityPositions(gNodes)
        : forcePriorityPositions(gNodes, gEdges);
    layoutPositionsRef.current = layoutPositions;

    const fullBounds = nodeBounds(gNodes, layoutPositions, isPath ? 2.6 : 1.75);
    const containerWidth = mount.clientWidth || 1;
    const containerHeight = mount.clientHeight || 1;
    const aspect = containerWidth / containerHeight;

    // Item 9: In Force + All (> 100 nodes), fit the initial camera to the key entities
    // (target + threats + VASPs) so the core intelligence is immediately legible, while
    // keeping maxDistance wide enough to zoom out over all 247 nodes.
    const isForceHubAll = !isPath && layout === 'force' && nodeCount > 100;
    const keyNodesForFit = isForceHubAll
      ? gNodes.filter(n => isKeyCategory(typeOf(n)))
      : gNodes;
    const fitBounds = isForceHubAll && keyNodesForFit.length > 0
      ? nodeBounds(keyNodesForFit, layoutPositions, 3.2)
      : fullBounds;

    const sizeFactor = Math.max(0.64, 1 - Math.log10(Math.max(nodeCount, 1)) * 0.16);
    const fullDistance = cameraDistanceFor(fullBounds, aspect, isPath ? 1.24 : 1.15);
    const initialDistance = cameraDistanceFor(
      fitBounds,
      aspect,
      isPath ? 1.24 : isForceHubAll ? 1.42 : 1.15
    );

    const camera = new THREE.PerspectiveCamera(45, aspect, 0.1, 400);
    camera.position.set(0, 0, initialDistance);
    camera.lookAt(0, 0, 0);
    cameraRef.current = camera;

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setClearColor(0x0a0d10, 1);
    renderer.domElement.style.display = 'block';
    mount.appendChild(renderer.domElement);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.minDistance = 3;
    controls.maxDistance = Math.max(48, fullDistance * 2.1);
    controlsRef.current = controls;

    const gridExtent = Math.max(52, Math.max(fullBounds.halfWidth, fullBounds.halfHeight) * 2.8);
    const grid = new THREE.GridHelper(gridExtent, 36, 0x1a2128, 0x10151a);
    grid.rotation.x = Math.PI / 2;
    grid.position.z = -0.9;
    scene.add(grid);

    const disposables: Array<{ dispose: () => void }> = [];
    const track = <T extends { dispose: () => void }>(resource: T): T => { disposables.push(resource); return resource; };

    const shapes = shapeTextures();
    const nodeById = new Map(gNodes.map(n => [n.id, n]));
    const rootNode = gNodes.find(n => typeOf(n) === 'suspect') ?? gNodes[0];
    const rootId = rootNode?.id ?? '';

    const neighbors = new Map<string, Set<string>>();
    for (const edge of gEdges) {
      if (!neighbors.has(edge.source)) neighbors.set(edge.source, new Set());
      if (!neighbors.has(edge.target)) neighbors.set(edge.target, new Set());
      neighbors.get(edge.source)!.add(edge.target);
      neighbors.get(edge.target)!.add(edge.source);
    }

    // B3 + Item 11: When the visible graph has < 30 nodes, emphasise ALL edges;
    // keep "top 10 flows" filtering only for hubs (>= 30 nodes).
    const isSmallGraph = gNodes.length < 30;
    const topFlowEdgeIds = isSmallGraph
      ? new Set(gEdges.map(e => e.id))
      : new Set(
          [...gEdges]
            .sort((a, b) => (b.totalValue ?? 0) - (a.totalValue ?? 0))
            .slice(0, 10)
            .map(e => e.id)
        );

    const nodeEntries: NodeEntry[] = [];
    const nodeEntryById = new Map<string, NodeEntry>();
    const shapeSprites: THREE.Sprite[] = [];

    for (const node of gNodes) {
      const t = typeOf(node);
      const shapeKey = shapeKeyOf(node);
      const width = computedNodeWidth(node, sizeFactor, isPath);
      const base = (layoutPositions.get(node.id) ?? new THREE.Vector3(0, 0, 0)).clone();
      const onPath = Boolean(node.data?.onPath);
      const isNormal = !isKeyCategory(t);
      const baseOpacity = isNormal ? 0.70 : 1.0;

      const shapePair = shapes[shapeKey] ?? shapes.unknown;
      const shapeMaterial = track(new THREE.SpriteMaterial({
        map: shapePair[0],
        transparent: true,
        opacity: baseOpacity,
        depthTest: false,
        depthWrite: false,
      }));
      const shape = new THREE.Sprite(shapeMaterial);
      shape.position.copy(base);
      shape.scale.set(width, width, 1);
      shape.renderOrder = t === 'suspect' ? 6 : (isThreatType(t) || isVaspType(t)) ? 5 : 3;
      shape.userData = { id: node.id };
      scene.add(shape);
      shapeSprites.push(shape);

      let pulse: THREE.Sprite | undefined;
      if (shapeKey === 'suspect_sanctioned') {
        const pulseMaterial = track(new THREE.SpriteMaterial({
          map: ringTexture(shapeKey),
          transparent: true,
          opacity: 0.45,
          depthTest: false,
          depthWrite: false,
        }));
        pulse = new THREE.Sprite(pulseMaterial);
        pulse.position.copy(base);
        pulse.scale.set(width * 1.15, width * 1.15, 1);
        pulse.renderOrder = 4;
        scene.add(pulse);
      }

      const entry: NodeEntry = {
        node, type: t, shapeKey, width, base, baseOpacity, shape, pulse, active: false, onPath,
      };
      nodeEntries.push(entry);
      nodeEntryById.set(node.id, entry);
    }

    // World units per screen pixel at initial camera distance (for exact 2-3px max ribbon width)
    const worldPerPx = (2 * initialDistance * Math.tan((45 * Math.PI) / 360)) / Math.max(containerHeight, 1);
    const upVec = new THREE.Vector3(0, 1, 0);

    // B9: Single InstancedMesh for ALL arrowheads (1 draw call for 250+ edges)
    const arrowGeo = track(new THREE.ConeGeometry(0.14, 0.38, 6));
    const arrowMat = track(new THREE.MeshBasicMaterial({
      color: 0xffffff,
      transparent: true,
      opacity: 0.92,
      depthWrite: false,
    }));
    const arrowInstanced = new THREE.InstancedMesh(arrowGeo, arrowMat, Math.max(1, gEdges.length));
    arrowInstanced.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    arrowInstanced.renderOrder = 4;
    const zeroMat = new THREE.Matrix4().makeScale(0, 0, 0);
    for (let i = 0; i < Math.max(1, gEdges.length); i++) {
      arrowInstanced.setMatrixAt(i, zeroMat);
      arrowInstanced.setColorAt(i, new THREE.Color('#ffffff'));
    }
    arrowInstanced.instanceMatrix.needsUpdate = true;
    if (arrowInstanced.instanceColor) arrowInstanced.instanceColor.needsUpdate = true;
    scene.add(arrowInstanced);

    const edgeEntries: EdgeEntry[] = [];
    const quietColor = new THREE.Color(EDGE_COLORS.quiet);
    const tempMatrix = new THREE.Matrix4();
    const tempScaleVec = new THREE.Vector3();

    gEdges.forEach((edge, idx) => {
      const sNode = nodeById.get(edge.source);
      const tNode = nodeById.get(edge.target);
      if (!sNode || !tNode) return;
      const a = layoutPositions.get(edge.source) ?? new THREE.Vector3(0, 0, 0);
      const b = layoutPositions.get(edge.target) ?? new THREE.Vector3(0, 0, 0);
      const dir = b.clone().sub(a);
      const len = dir.length();
      if (len < 1e-4) return;

      const mid = a.clone().add(b).multiplyScalar(0.5);
      const curveOffset = isPath
        ? 0
        : edge.hasReverse
          ? Math.min(0.95, len * 0.18)
          : Math.min(0.35, len * 0.055);
      const normal = new THREE.Vector3(-dir.y, dir.x, 0).normalize().multiplyScalar(curveOffset);
      const control = mid.add(normal);
      const curve = new THREE.QuadraticBezierCurve3(a, control, b);
      const curvePts = curve.getPoints(isPath ? 24 : 16);

      const onPath = edge.onPath === true;
      const outsideWindow = edge.outsideWindow === true;
      const touchesImportant = isThreatType(typeOf(sNode)) || isThreatType(typeOf(tNode))
        || isVaspType(typeOf(sNode)) || isVaspType(typeOf(tNode));
      const emphasizedByDefault = isPath || isSmallGraph || onPath || touchesImportant || topFlowEdgeIds.has(edge.id);

      // B3: Keep attribution edge GREEN even when outside window (rendered dashed)
      const dirHex = onPath
        ? EDGE_COLORS.attribution
        : edge.direction === 'outgoing'
          ? EDGE_COLORS.outgoing
          : edge.direction === 'incoming'
            ? EDGE_COLORS.incoming
            : EDGE_COLORS.peer;
      const directionColor = new THREE.Color(dirHex);

      let line: THREE.Line | undefined;
      let lineMaterial: THREE.LineBasicMaterial | THREE.LineDashedMaterial | undefined;
      let ribbon: THREE.Mesh | undefined;
      let ribbonMaterial: THREE.MeshBasicMaterial | undefined;

      if (outsideWindow) {
        const lineGeo = track(new THREE.BufferGeometry().setFromPoints(curve.getPoints(36)));
        lineMaterial = track(new THREE.LineDashedMaterial({
          color: directionColor.clone(),
          dashSize: Math.max(0.28, len * 0.045),
          gapSize: Math.max(0.18, len * 0.03),
          transparent: true,
          opacity: 0.85,
          depthWrite: false,
        }));
        line = new THREE.Line(lineGeo, lineMaterial);
        line.computeLineDistances();
        line.renderOrder = 2;
        scene.add(line);
      } else if (emphasizedByDefault) {
        // B3: Log-scaled width, hard-capped at 3.0px (2-3px crisp flat ribbon)
        const totalVal = Math.max(0, edge.totalValue ?? 0);
        const pxWidth = isPath
          ? 2.8
          : Math.min(3.0, Math.max(1.8, 1.8 + Math.log10(1 + totalVal) * 0.28));
        const halfW = (pxWidth * worldPerPx) * 0.5;
        const ribbonGeo = track(buildRibbonGeometry(curvePts, halfW));
        ribbonMaterial = track(new THREE.MeshBasicMaterial({
          color: directionColor.clone(),
          transparent: true,
          opacity: onPath ? 0.88 : 0.72,
          side: THREE.DoubleSide,
          depthWrite: false,
        }));
        ribbon = new THREE.Mesh(ribbonGeo, ribbonMaterial);
        ribbon.renderOrder = onPath ? 3 : 2;
        scene.add(ribbon);
      } else {
        // B3 & B9: Quiet thin 1px neutral grey line at 15% opacity, no arrowheads at rest
        const lineGeo = track(new THREE.BufferGeometry().setFromPoints(curvePts));
        lineMaterial = track(new THREE.LineBasicMaterial({
          color: quietColor.clone(),
          transparent: true,
          opacity: 0.15,
          depthWrite: false,
        }));
        line = new THREE.Line(lineGeo, lineMaterial);
        line.renderOrder = 1;
        scene.add(line);
      }

      // Arrowhead placement (t = 0.54 along curve, scaled cleanly to world units)
      const arrowT = isPath ? 0.52 : 0.55;
      const arrowPos = curve.getPoint(arrowT);
      arrowPos.z += 0.02;
      const tangent = curve.getTangent(arrowT).normalize();
      const arrowQuat = new THREE.Quaternion().setFromUnitVectors(upVec, tangent);
      const arrowScale = isPath
        ? Math.max(1.35, worldPerPx * 46)
        : Math.min(1.15, Math.max(0.55, worldPerPx * (onPath ? 36 : 29)));

      // Sample 9 points for fast 2D screen-space edge hover picking
      const samplePoints = curve.getPoints(8);

      edgeEntries.push({
        edge,
        idx,
        source: edge.source,
        target: edge.target,
        directionColor,
        quietColor,
        emphasizedByDefault,
        onPath,
        outsideWindow,
        line,
        lineMaterial,
        ribbon,
        ribbonMaterial,
        arrowPos,
        arrowQuat,
        arrowScale,
        samplePoints,
      });
    });

    const edgeById = new Map(edgeEntries.map(e => [e.edge.id, e]));
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    const projVec = new THREE.Vector3();

    const projectToScreen = (worldPos: THREE.Vector3, width: number, height: number) => {
      projVec.copy(worldPos).project(camera);
      return {
        x: ((projVec.x + 1) / 2) * width,
        y: ((-projVec.y + 1) / 2) * height,
      };
    };

    const pickNode = (): NodeEntry | null => {
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(shapeSprites, false);
      const id = hits[0]?.object.userData?.id as string | undefined;
      return id ? nodeEntryById.get(id) ?? null : null;
    };

    // Fast 2D screen-space edge picker — zero GPU TubeGeometry collider overhead
    const pickEdge2D = (px: number, py: number, rectW: number, rectH: number): EdgeEntry | null => {
      let best: EdgeEntry | null = null;
      let bestDistSq = 49; // 7px threshold
      for (const ee of edgeEntries) {
        const pts = ee.samplePoints;
        let prev = projectToScreen(pts[0], rectW, rectH);
        for (let i = 1; i < pts.length; i++) {
          const curr = projectToScreen(pts[i], rectW, rectH);
          const dSq = distToSegmentSq(px, py, prev.x, prev.y, curr.x, curr.y);
          if (dSq < bestDistSq) {
            bestDistSq = dSq;
            best = ee;
          }
          prev = curr;
        }
      }
      return best;
    };

    let pointerDownPos = { x: 0, y: 0 };
    const onPointerDown = (event: PointerEvent) => {
      pointerDownPos = { x: event.clientX, y: event.clientY };
    };

    const onPointerMove = (event: PointerEvent) => {
      const rect = renderer.domElement.getBoundingClientRect();
      const px = event.clientX - rect.left;
      const py = event.clientY - rect.top;
      pointer.x = (px / rect.width) * 2 - 1;
      pointer.y = -(py / rect.height) * 2 + 1;

      const nodeHit = pickNode();
      if (nodeHit) {
        const newId = nodeHit.node.id;
        stateRef.current.hoveredNode = newId;
        stateRef.current.hoveredEdge = null;
        renderer.domElement.style.cursor = 'pointer';

        // Item 8: Treat ALL threat nodes as heavily as VASPs and Target (equal weight 6)
        // so hover tooltips never cover any key entity on the canvas.
        const camDistNow = camera.position.distanceTo(controls.target) || initialDistance;
        const pxPerWorldNow = rect.height / (2 * camDistNow * Math.tan((45 * Math.PI) / 360));
        const avoidPts: Array<{ x: number; y: number; weight?: number; radius?: number }> = [];
        for (const ke of nodeEntries) {
          if (!isKeyCategory(ke.type)) continue;
          const p = projectToScreen(ke.shape.position, rect.width, rect.height);
          const screenR = Math.max(14, ke.shape.scale.x * 0.34 * pxPerWorldNow);
          avoidPts.push({
            x: p.x,
            y: p.y,
            weight: 6,
            radius: screenR,
          });
        }
        const pos = computeTooltipCoords(px, py, rect.width, rect.height, 240, 185, avoidPts);
        setHoverEdge(null);
        setHoverNode({ node: nodeHit.node, x: pos.x, y: pos.y });
        return;
      }

      const edgeHit = pickEdge2D(px, py, rect.width, rect.height);
      if (edgeHit) {
        stateRef.current.hoveredNode = null;
        stateRef.current.hoveredEdge = edgeHit.edge.id;
        renderer.domElement.style.cursor = 'pointer';
        const srcNode = nodeById.get(edgeHit.source);
        const dstNode = nodeById.get(edgeHit.target);
        const pos = computeTooltipCoords(px, py, rect.width, rect.height, 240, 132);
        setHoverNode(null);
        setHoverEdge({
          edge: edgeHit.edge,
          sourceLabel: displayLabelById.get(edgeHit.source) ?? (srcNode ? shortEntityLabel(srcNode) : trunc(edgeHit.source)),
          targetLabel: displayLabelById.get(edgeHit.target) ?? (dstNode ? shortEntityLabel(dstNode) : trunc(edgeHit.target)),
          x: pos.x,
          y: pos.y,
        });
        return;
      }

      if (stateRef.current.hoveredNode !== null || stateRef.current.hoveredEdge !== null) {
        stateRef.current.hoveredNode = null;
        stateRef.current.hoveredEdge = null;
        renderer.domElement.style.cursor = 'grab';
      }
      setHoverNode(null);
      setHoverEdge(null);
    };

    const onPointerLeave = () => {
      stateRef.current.hoveredNode = null;
      stateRef.current.hoveredEdge = null;
      setHoverNode(null);
      setHoverEdge(null);
    };

    // B4: Clicking a non-target node pins its highlight until empty canvas is clicked;
    // clicking target inspects it without lighting up 246 edges.
    const onClick = (event: MouseEvent) => {
      const moved = Math.hypot(event.clientX - pointerDownPos.x, event.clientY - pointerDownPos.y);
      if (moved > 5) return; // Ignore orbit pan/drag release

      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;

      const hit = pickNode();
      if (!hit) {
        stateRef.current.pinnedNode = null;
        setPinnedId(null);
        clickRef.current?.(null);
        return;
      }
      if (hit.type === 'suspect') {
        stateRef.current.pinnedNode = null;
        setPinnedId(null);
        clickRef.current?.(hit.node);
        return;
      }
      const nextPin = stateRef.current.pinnedNode === hit.node.id ? null : hit.node.id;
      stateRef.current.pinnedNode = nextPin;
      setPinnedId(nextPin);
      clickRef.current?.(hit.node);
    };

    renderer.domElement.addEventListener('pointerdown', onPointerDown);
    renderer.domElement.addEventListener('pointermove', onPointerMove);
    renderer.domElement.addEventListener('pointerleave', onPointerLeave);
    renderer.domElement.addEventListener('click', onClick);
    renderer.domElement.style.cursor = 'grab';

    const resize = () => {
      const width = mount.clientWidth || 1;
      const height = mount.clientHeight || 1;
      renderer.setSize(width, height);
      renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(mount);

    let frame = 0;
    const clock = new THREE.Clock();

    const animate = () => {
      frame = requestAnimationFrame(animate);
      const t = clock.getElapsedTime();
      const hoveredNodeId = stateRef.current.hoveredNode;
      const hoveredEdgeId = stateRef.current.hoveredEdge;
      const pinnedNodeId = stateRef.current.pinnedNode;
      const hoveredEdgeObj = hoveredEdgeId ? edgeById.get(hoveredEdgeId) ?? null : null;

      // B4: Hovering the TARGET leaves the graph calm (no edge highlight, no dimming).
      // Hovering any OTHER node highlights only its edges and dims everything else to ~8%.
      // Clicking a non-target node pins its highlight until empty canvas is clicked.
      const hoveredIsTarget = hoveredNodeId !== null && hoveredNodeId === rootId;
      const focusNodeId = (!hoveredIsTarget && hoveredNodeId)
        ? hoveredNodeId
        : pinnedNodeId;
      const hasFocus = Boolean(focusNodeId || hoveredEdgeObj);

      const rectW = mount.clientWidth || 1;
      const rectH = mount.clientHeight || 1;
      const camDist = camera.position.distanceTo(controls.target) || initialDistance;
      const pxPerWorld = rectH / (2 * camDist * Math.tan((45 * Math.PI) / 360));

      for (const entry of nodeEntries) {
        const isActive = hoveredNodeId === entry.node.id
          || pinnedNodeId === entry.node.id
          || (hoveredEdgeObj != null && (hoveredEdgeObj.source === entry.node.id || hoveredEdgeObj.target === entry.node.id));
        if (isActive !== entry.active) {
          entry.active = isActive;
          const pair = shapes[entry.shapeKey] ?? shapes.unknown;
          entry.shape.material.map = pair[isActive ? 1 : 0];
        }

        // Item 9: Guarantee minimum on-screen sphere radius for target (>= 12px) and
        // threats/VASPs (>= 8.5-9.5px) even when zoomed out on large hubs (e.g. Force + All).
        let baseW = entry.width;
        if (pxPerWorld > 0) {
          const minRadiusPx = entry.type === 'suspect'
            ? 12
            : entry.type === 'vasp'
              ? 9.5
              : isThreatType(entry.type)
                ? 8.5
                : 0;
          if (minRadiusPx > 0) {
            const minWorldW = minRadiusPx / (0.315 * pxPerWorld);
            if (baseW < minWorldW) baseW = minWorldW;
          }
        }

        const scaleBoost = isActive ? 1.15 : 1.0;
        const s = baseW * scaleBoost;
        entry.shape.scale.set(s, s, 1);

        let opacity = entry.baseOpacity;
        if (focusNodeId) {
          const isRelated = focusNodeId === entry.node.id
            || Boolean(neighbors.get(focusNodeId)?.has(entry.node.id));
          opacity = isRelated ? 1.0 : 0.08;
        } else if (hoveredEdgeObj) {
          const isEndpoint = hoveredEdgeObj.source === entry.node.id || hoveredEdgeObj.target === entry.node.id;
          opacity = isEndpoint ? 1.0 : 0.08;
        }
        entry.shape.material.opacity = opacity;

        if (entry.pulse) {
          entry.pulse.position.copy(entry.shape.position);
          const phase = (t * 0.45) % 1;
          const ps = baseW * (1.06 + phase * 0.72);
          entry.pulse.scale.set(ps, ps, 1);
          entry.pulse.material.opacity = 0.48 * (1 - phase) * (opacity < 0.2 ? 0.15 : 1);
        }
      }

      // Update edges & single InstancedMesh arrowheads
      let arrowDirty = false;
      for (const ee of edgeEntries) {
        const isHot = hoveredEdgeObj
          ? hoveredEdgeObj.edge.id === ee.edge.id
          : focusNodeId
            ? (focusNodeId === ee.source || focusNodeId === ee.target)
            : false;

        const showArrow = isHot || (!hasFocus && ee.emphasizedByDefault);

        if (ee.ribbon && ee.ribbonMaterial) {
          ee.ribbonMaterial.color.copy(ee.directionColor);
          if (isHot) {
            ee.ribbonMaterial.opacity = 0.96;
          } else if (hasFocus) {
            ee.ribbonMaterial.opacity = 0.08;
          } else {
            ee.ribbonMaterial.opacity = ee.onPath ? 0.88 : 0.72;
          }
        } else if (ee.line && ee.lineMaterial) {
          if (ee.outsideWindow) {
            ee.lineMaterial.color.copy(ee.directionColor); // stays green dashed
            ee.lineMaterial.opacity = isHot ? 0.98 : hasFocus ? 0.08 : 0.85;
          } else if (isHot) {
            ee.lineMaterial.color.copy(ee.directionColor);
            ee.lineMaterial.opacity = 0.95;
          } else if (hasFocus) {
            ee.lineMaterial.color.copy(ee.quietColor);
            ee.lineMaterial.opacity = 0.06;
          } else {
            ee.lineMaterial.color.copy(ee.quietColor);
            ee.lineMaterial.opacity = 0.15;
          }
        }

        if (showArrow) {
          const s = ee.arrowScale * (isHot ? 1.18 : 1.0);
          tempScaleVec.set(s, s, s);
          tempMatrix.compose(ee.arrowPos, ee.arrowQuat, tempScaleVec);
          arrowInstanced.setMatrixAt(ee.idx, tempMatrix);
          arrowInstanced.setColorAt(ee.idx, ee.directionColor);
          arrowDirty = true;
        } else {
          arrowInstanced.setMatrixAt(ee.idx, zeroMat);
          arrowDirty = true;
        }
      }

      if (arrowDirty) {
        arrowInstanced.instanceMatrix.needsUpdate = true;
        if (arrowInstanced.instanceColor) arrowInstanced.instanceColor.needsUpdate = true;
      }

      controls.update();
      renderer.render(scene, camera);

      // B5 + Item 10: Update 2D HTML permanent labels with fast AABB collision avoidance.
      // Seed placedRects with every visible key node's sphere bounding box so NO label
      // ever covers a sphere (keeping Binance's bank icon & threat icons unobstructed).
      // Dimmed nodes during hover/pin hide their labels completely (no ghost text).
      const placedRects: Array<{ l: number; t: number; r: number; b: number }> = [];
      const sphereRadiusPx = new Map<string, number>();

      for (const spec of permanentLabels) {
        const entry = nodeEntryById.get(spec.nodeId);
        if (!entry) continue;
        if (hasFocus && entry.shape.material.opacity < 0.2) continue;
        const sp = projectToScreen(entry.shape.position, rectW, rectH);
        const sr = Math.max(13, entry.shape.scale.x * 0.36 * pxPerWorld);
        sphereRadiusPx.set(spec.nodeId, sr);
        placedRects.push({ l: sp.x - sr, t: sp.y - sr, r: sp.x + sr, b: sp.y + sr });
      }

      const rootScreen = rootNode && nodeEntryById.has(rootNode.id)
        ? projectToScreen(nodeEntryById.get(rootNode.id)!.shape.position, rectW, rectH)
        : { x: rectW / 2, y: rectH / 2 };

      const showPermLabels = isPath || labelsRef.current;

      for (const spec of permanentLabels) {
        const el = labelRefs.current[spec.nodeId];
        if (!el) continue;
        const entry = nodeEntryById.get(spec.nodeId);
        if (!entry || !showPermLabels) {
          el.style.opacity = '0';
          continue;
        }

        const sp = projectToScreen(entry.shape.position, rectW, rectH);
        el.dataset.sx = String(Math.round(sp.x));
        el.dataset.sy = String(Math.round(sp.y));

        // Item 4 & Item 10: Hide the hovered node's own permanent label while its
        // tooltip is open, and hide labels of dimmed nodes completely (no ghost text).
        const nodeOpacity = entry.shape.material.opacity;
        if (hoveredNodeId === spec.nodeId || (hasFocus && nodeOpacity < 0.2)) {
          el.style.opacity = '0';
          continue;
        }

        const w = el.offsetWidth || 88;
        const h = el.offsetHeight || 22;
        const sr = sphereRadiusPx.get(spec.nodeId) ?? 18;

        // Place directly centered below each node in Path & Radial views (and for target/VASP
        // in Force view) so every pill reads unambiguously as that node's own label rather than
        // drifting sideways toward a neighbouring grey wallet node.
        let bx = sp.x - w / 2;
        let by = sp.y + sr + 7;
        if (isPath) {
          bx = sp.x - w / 2;
          by = sp.y + sr + 14;
        } else if (layout === 'radial' || entry.type === 'suspect' || entry.type === 'vasp') {
          bx = sp.x - w / 2;
          by = sp.y + sr + (entry.type === 'suspect' ? 10 : 7);
        } else {
          const dx = sp.x - rootScreen.x;
          const dy = sp.y - rootScreen.y;
          const dist = Math.hypot(dx, dy) || 1;
          const ux = dx / dist;
          const uy = dy / dist;
          bx = sp.x + ux * (sr + w * 0.44 + 8) - w / 2;
          by = sp.y + uy * (sr + h * 0.72 + 8) - h / 2;
        }

        // Collision avoidance against all visible key spheres and higher-priority labels
        const collides = (l: number, top: number) =>
          placedRects.some(rc => !(l + w + 4 < rc.l || l - 4 > rc.r || top + h + 3 < rc.t || top - 3 > rc.b));

        let placed = false;
        const aboveOffset = -(2 * sr + h + 14);
        const offsets = layout === 'radial' && !isPath
          ? [
              [0, 0],
              [0, 12],
              [0, aboveOffset],
              [0, 24],
              [0, aboveOffset - 12],
              [14, 0], [-14, 0],
              [14, 14], [-14, 14],
              [14, aboveOffset], [-14, aboveOffset],
              [28, 0], [-28, 0],
              [0, 38], [0, aboveOffset - 26],
            ]
          : [
              [0, 0],
              [0, 18], [0, -18],
              [22, 0], [-22, 0],
              [0, 36], [0, -36],
              [32, 20], [-32, 20],
              [32, -20], [-32, -20],
              [0, 54], [0, -54],
              [56, 0], [-56, 0],
              [48, 34], [-48, 34],
              [48, -34], [-48, -34],
            ];
        let fx = bx, fy = by;
        for (const [ox, oy] of offsets) {
          const cx = Math.max(8, Math.min(rectW - w - 8, bx + ox));
          const cy = Math.max(8, Math.min(rectH - h - 8, by + oy));
          if (!collides(cx, cy)) {
            fx = cx;
            fy = cy;
            placed = true;
            break;
          }
        }

        if (!placed && !isPath && spec.priority >= 4) {
          el.style.opacity = '0';
          continue;
        }
        placedRects.push({ l: fx, t: fy, r: fx + w, b: fy + h });
        el.style.transform = `translate3d(${Math.round(fx)}px, ${Math.round(fy)}px, 0)`;
        el.style.opacity = '0.96';
      }

      // B6: Position Path View edge label directly above the path midpoint
      if (isPath && pathEdgeLabelRef.current && edgeEntries.length > 0) {
        const pe = edgeEntries[0];
        const midScreen = projectToScreen(pe.arrowPos, rectW, rectH);
        const el = pathEdgeLabelRef.current;
        const lw = el.offsetWidth || 220;
        const lh = el.offsetHeight || 26;
        el.style.transform = `translate3d(${Math.round(midScreen.x - lw / 2)}px, ${Math.round(midScreen.y - lh - 22)}px, 0)`;
        el.style.opacity = '1';
      }
    };
    animate();

    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      renderer.domElement.removeEventListener('pointerdown', onPointerDown);
      renderer.domElement.removeEventListener('pointermove', onPointerMove);
      renderer.domElement.removeEventListener('pointerleave', onPointerLeave);
      renderer.domElement.removeEventListener('click', onClick);
      controls.dispose();
      grid.dispose();
      arrowInstanced.dispose();
      disposables.forEach(resource => resource.dispose());
      renderer.dispose();
      cameraRef.current = null;
      controlsRef.current = null;
      if (renderer.domElement.parentElement === mount) mount.removeChild(renderer.domElement);
    };
  }, [activeGraph, layout, permanentLabels, displayLabelById, pathMeta]);

  const zoom = (factor: number) => {
    const cam = cameraRef.current, controls = controlsRef.current;
    if (!cam || !controls) return;
    cam.position.sub(controls.target).multiplyScalar(factor).add(controls.target);
    controls.update();
  };

  const resetView = () => {
    const cam = cameraRef.current, controls = controlsRef.current;
    if (!cam || !controls) return;
    const positions = layoutPositionsRef.current;
    const isForceHubAll = !activeGraph.isPath && layout === 'force' && activeGraph.nodes.length > 100;
    const fitNodes = isForceHubAll
      ? activeGraph.nodes.filter(n => isKeyCategory(typeOf(n)))
      : activeGraph.nodes;
    const bounds = nodeBounds(
      fitNodes.length > 0 ? fitNodes : activeGraph.nodes,
      positions,
      activeGraph.isPath ? 2.6 : isForceHubAll ? 3.2 : 1.75
    );
    const dist = cameraDistanceFor(
      bounds,
      cam.aspect || 1,
      activeGraph.isPath ? 1.24 : isForceHubAll ? 1.42 : 1.15
    );
    cam.position.set(0, 0, dist);
    controls.target.set(0, 0, 0);
    cam.lookAt(0, 0, 0);
    controls.update();
  };

  const hovered = hoverNode?.node;
  const hoveredType = hovered ? typeOf(hovered) : 'unknown';
  const hoveredColor = COLORS[hoveredType] ?? COLORS.unknown;

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%', minHeight: 400, overflow: 'hidden' }}>
      <div ref={mountRef} style={{ width: '100%', height: '100%' }} />

      {/* B5: 2D HTML Permanent Label Overlay (Target, Threats, VASPs only; collision-avoided) */}
      <div style={{ position: 'absolute', inset: 0, pointerEvents: 'none', overflow: 'hidden', zIndex: 2 }}>
        {permanentLabels.map(spec => {
          const borderColor = spec.tone === 'target'
            ? 'rgba(245,165,36,0.55)'
            : spec.tone === 'vasp'
              ? 'rgba(34,211,138,0.55)'
              : 'rgba(239,68,68,0.5)';
          const textColor = spec.tone === 'target'
            ? '#fde68a'
            : spec.tone === 'vasp'
              ? '#86efac'
              : '#fca5a5';
          return (
            <div
              key={spec.nodeId}
              ref={el => { labelRefs.current[spec.nodeId] = el; }}
              data-label-node={spec.nodeId}
              className="mono"
              style={{
                position: 'absolute',
                left: 0,
                top: 0,
                opacity: 0,
                padding: spec.subText ? '4px 9px' : '2px 7px',
                borderRadius: 4,
                background: 'rgba(10,14,18,0.88)',
                border: `1px solid ${borderColor}`,
                color: textColor,
                fontSize: spec.subText ? 11 : 10,
                fontWeight: 600,
                whiteSpace: 'nowrap',
                lineHeight: 1.25,
                textAlign: 'center',
                boxShadow: '0 2px 8px rgba(0,0,0,0.45)',
              }}
            >
              <div>{spec.text}</div>
              {spec.subText && (
                <div style={{ fontSize: 9, color: '#94a3b8', fontWeight: 400, marginTop: 1 }}>{spec.subText}</div>
              )}
            </div>
          );
        })}

        {/* B6: Path View Edge Label */}
        {pathBanner && (
          <div
            ref={pathEdgeLabelRef}
            className="mono"
            data-testid="path-edge-label"
            style={{
              position: 'absolute',
              left: 0,
              top: 0,
              opacity: 0,
              padding: '4px 10px',
              borderRadius: 5,
              background: 'rgba(10,16,20,0.94)',
              border: `1px solid ${pathBanner.outsideWindow ? 'rgba(34,211,138,0.6)' : 'rgba(34,211,138,0.55)'}`,
              color: '#86efac',
              fontSize: 11,
              fontWeight: 600,
              whiteSpace: 'nowrap',
              boxShadow: '0 4px 14px rgba(0,0,0,0.45)',
            }}
          >
            {pathBanner.edgeLabel}
          </div>
        )}
      </div>

      {/* B6 + Item 5: Path View Narrative Caption (wide box + non-breaking UTC date) */}
      {pathBanner && (
        <div
          data-testid="path-caption"
          style={{
            position: 'absolute',
            left: '50%',
            bottom: 78,
            transform: 'translateX(-50%)',
            padding: '9px 18px',
            borderRadius: 6,
            background: 'rgba(15,19,23,0.92)',
            border: '1px solid var(--line-strong)',
            color: '#e2e8f0',
            fontSize: 12,
            lineHeight: 1.45,
            textAlign: 'center',
            pointerEvents: 'none',
            zIndex: 3,
            width: 'max-content',
            maxWidth: 'min(760px, calc(100% - 32px))',
          }}
        >
          <div>
            {pathBanner.captionPrefix}
            {pathBanner.dateUtc && (
              <>
                {' on '}
                <span style={{ whiteSpace: 'nowrap', fontWeight: 600 }}>{pathBanner.dateUtc}</span>
              </>
            )}
            {pathBanner.captionSuffix}
          </div>
          {pathBanner.outsideWindow && (
            <div className="mono" style={{ marginTop: 4, fontSize: 10, color: '#f5a524' }}>
              Outside selected {pathBanner.timeframeLabel || 'time'} window
              {pathBanner.dateUtc ? (
                <> (<span style={{ whiteSpace: 'nowrap' }}>{pathBanner.dateUtc}</span>)</>
              ) : null}
            </div>
          )}
        </div>
      )}

      {/* Top-Left Controls */}
      <div style={{ position: 'absolute', left: 12, top: 12, display: 'flex', alignItems: 'center', gap: 4, padding: 4, background: 'rgba(15,19,23,.92)', border: '1px solid var(--line)', borderRadius: 5, zIndex: 4 }}>
        <button
          data-testid="btn-path"
          className={`mini-button ${pathMode && hasPath ? 'active' : ''}`}
          onClick={() => hasPath && setPathMode(true)}
          disabled={!hasPath}
          title={hasPath ? 'Focus on VASP attribution path' : 'No VASP attribution path found'}
          style={!hasPath ? { opacity: 0.45, cursor: 'not-allowed' } : undefined}
        >
          Path
        </button>
        <button
          data-testid="btn-full"
          className={`mini-button ${!(pathMode && hasPath) ? 'active' : ''}`}
          onClick={() => setPathMode(false)}
          title="Show traced wallet network"
        >
          Full
        </button>
        <button className="mini-button" aria-label="Zoom in" onClick={() => zoom(0.78)}>+</button>
        <button className="mini-button" aria-label="Zoom out" onClick={() => zoom(1.28)}>−</button>
        <button className="mini-button" aria-label="Reset view" onClick={resetView}>⌖</button>
        {pinnedId && (
          <button
            className="mini-button"
            onClick={() => {
              stateRef.current.pinnedNode = null;
              setPinnedId(null);
              clickRef.current?.(null);
            }}
            title="Clear pinned highlight"
            style={{ color: '#f5a524', borderColor: 'rgba(245,165,36,0.45)' }}
          >
            Unpin
          </button>
        )}
      </div>

      {/* B8: Compact Two-Row Legend matching actual glossy spheres and edges */}
      <div
        data-testid="graph-legend"
        style={{
          position: 'absolute',
          left: 12,
          bottom: 12,
          display: 'flex',
          flexDirection: 'column',
          gap: 5,
          padding: '7px 11px',
          background: 'rgba(15,19,23,.92)',
          border: '1px solid var(--line)',
          borderRadius: 5,
          fontSize: 10,
          color: 'var(--ink-2)',
          maxWidth: 'calc(100% - 24px)',
          zIndex: 4,
        }}
      >
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 10 }}>
          <span className="mono" style={{ color: 'var(--ink-3)', fontWeight: 600 }}>Nodes:</span>
          <span>
            <i style={{ display: 'inline-block', width: 9, height: 9, borderRadius: '50%', background: 'radial-gradient(circle at 30% 30%, #fde68a, #f5a524 60%, #92540a)', marginRight: 5, verticalAlign: 'middle' }} />
            Target
          </span>
          <span>
            <i style={{ display: 'inline-block', width: 9, height: 9, borderRadius: '50%', background: 'radial-gradient(circle at 30% 30%, #fde68a, #f5a524 60%, #92540a)', boxShadow: '0 0 0 2px #ef4444', marginRight: 6, verticalAlign: 'middle' }} />
            Sanctioned target
          </span>
          <span>
            <i style={{ display: 'inline-block', width: 9, height: 9, borderRadius: '50%', background: 'radial-gradient(circle at 30% 30%, #fca5a5, #ef4444 60%, #7f1d1d)', boxShadow: '0 0 6px rgba(239,68,68,0.65)', marginRight: 5, verticalAlign: 'middle' }} />
            Threat / Mixer
          </span>
          <span>
            <i style={{ display: 'inline-block', width: 9, height: 9, borderRadius: '50%', background: 'radial-gradient(circle at 30% 30%, #86efac, #22d38a 60%, #0d6641)', boxShadow: '0 0 6px rgba(34,211,138,0.65)', marginRight: 5, verticalAlign: 'middle' }} />
            VASP
          </span>
          <span>
            <i style={{ display: 'inline-block', width: 8, height: 8, borderRadius: '50%', background: 'radial-gradient(circle at 30% 30%, #8b98a5, #5b6673 65%, #333b44)', opacity: 0.72, marginRight: 5, verticalAlign: 'middle' }} />
            Wallet
          </span>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 10 }}>
          <span className="mono" style={{ color: 'var(--ink-3)', fontWeight: 600 }}>Edges:</span>
          <span style={{ color: '#f5a524' }}>━▸ Outgoing</span>
          <span style={{ color: '#5b8def' }}>━▸ Incoming</span>
          <span style={{ color: '#22d38a' }}>━▸ Attribution</span>
          <span style={{ color: '#22d38a' }}>╌▸ Outside window</span>
          <span style={{ color: '#7a8794' }}>── Other flows</span>
        </div>
      </div>

      {/* Node Tooltip */}
      {hovered && hoverNode && (() => {
        const nodeRisk = hovered.data?.risk;
        const riskTone = nodeRisk === undefined
          ? '#7a8794'
          : nodeRisk >= 80 ? '#ff4050' : nodeRisk >= 60 ? '#f5a524' : nodeRisk >= 40 ? '#eab308' : '#22d38a';
        const badgeColor = hovered.data?.isSanctioned ? '#ef4444' : hoveredColor;
        const vaspDisplay = hoveredType === 'vasp'
          ? formatVaspEntity({
              vaspName: hovered.data?.entityName || hovered.data?.label,
              vaspType: hovered.data?.vaspType,
              address: hovered.data?.address,
            })
          : null;
        const tooltipTitle = vaspDisplay
          ? vaspDisplay.title
          : hovered.data?.entityName;
        const tooltipSubtitle = vaspDisplay ? vaspDisplay.subtitle : null;
        return (
          <div
            data-testid="node-tooltip"
            style={{
              position: 'absolute',
              left: hoverNode.x,
              top: hoverNode.y,
              width: 236,
              padding: 10,
              color: '#e6ebf1',
              background: 'rgba(15,19,23,.97)',
              border: `1px solid ${hovered.data?.isSanctioned ? 'rgba(239,68,68,.65)' : '#2d3844'}`,
              borderRadius: 5,
              fontSize: 11,
              pointerEvents: 'none',
              zIndex: 6,
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, color: badgeColor, letterSpacing: '.08em' }}>
              <span style={{ width: 7, height: 7, borderRadius: '50%', background: badgeColor, display: 'inline-block' }} />
              {hovered.data?.isSanctioned
                ? (hovered.data?.sanctionType ? `THREAT · ${hovered.data.sanctionType.toUpperCase()}` : 'SANCTIONED / EXPLOITER')
                : hoveredType === 'intermediary' ? 'WALLET' : hoveredType.toUpperCase()}
            </div>
            {tooltipTitle && (
              <div style={{ marginTop: 4, fontWeight: 600, color: '#f3f6fa', fontSize: 11 }}>{tooltipTitle}</div>
            )}
            {tooltipSubtitle && (
              <div className="mono" style={{ marginTop: 1, color: '#94a3b8', fontSize: 10 }}>{tooltipSubtitle}</div>
            )}
            <div className="mono" style={{ margin: '6px 0', color: '#b6c0cc', fontSize: 10, overflowWrap: 'anywhere' }}>
              {hovered.data?.address || hovered.data?.label || hovered.id}
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span>Risk score</span>
              <strong style={{ color: riskTone }}>{nodeRisk !== undefined ? `${nodeRisk}/100` : 'Unscored'}</strong>
            </div>
            {hovered.data?.confidence !== undefined && (
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span>Attribution conf.</span>
                <strong>{hovered.data.confidence}%</strong>
              </div>
            )}
            {hovered.data?.balance !== undefined && (
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span>Balance</span>
                <strong>{Number(hovered.data.balance).toFixed(4)} ETH</strong>
              </div>
            )}
            {(hovered.data?.totalFlow ?? 0) > 0 && hoveredType !== 'suspect' && (
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span>Linked volume</span>
                <strong className="mono">{Number(hovered.data.totalFlow).toFixed(4)} ETH</strong>
              </div>
            )}
          </div>
        );
      })()}

      {/* Edge Tooltip */}
      {hoverEdge && !hovered && (() => {
        const e = hoverEdge.edge;
        const tag = e.onPath
          ? 'ATTRIBUTION PATH'
          : e.direction === 'outgoing'
            ? 'OUTGOING FLOW'
            : e.direction === 'incoming'
              ? 'INCOMING FLOW'
              : 'TRANSFER';
        const tagColor = e.onPath
          ? '#22d38a'
          : e.direction === 'outgoing'
            ? '#f5a524'
            : e.direction === 'incoming'
              ? '#5b8def'
              : '#9aa7b4';
        return (
          <div
            data-testid="edge-tooltip"
            style={{
              position: 'absolute',
              left: hoverEdge.x,
              top: hoverEdge.y,
              width: 236,
              padding: 10,
              color: '#e6ebf1',
              background: 'rgba(15,19,23,.97)',
              border: `1px solid ${e.outsideWindow ? 'rgba(34,211,138,.55)' : '#2d3844'}`,
              borderRadius: 5,
              fontSize: 11,
              pointerEvents: 'none',
              zIndex: 6,
            }}
          >
            <div style={{ fontWeight: 700, color: tagColor, letterSpacing: '.08em', fontSize: 10 }}>
              {tag}
            </div>
            <div className="mono" style={{ margin: '6px 0', color: '#cbd5e1', fontSize: 10 }}>
              {hoverEdge.sourceLabel} → {hoverEdge.targetLabel}
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 2 }}>
              <span style={{ color: '#9aa7b4' }}>Transactions</span>
              <strong className="mono">{e.txCount ?? 1}</strong>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span style={{ color: '#9aa7b4' }}>Total value</span>
              <strong className="mono">{Number(e.totalValue ?? 0).toFixed(4)} {e.asset || 'ETH'}</strong>
            </div>
            {e.outsideWindow && (
              <div className="mono" style={{ marginTop: 6, color: '#f5a524', fontSize: 10 }}>
                Outside selected time window
              </div>
            )}
          </div>
        );
      })()}
    </div>
  );
}
