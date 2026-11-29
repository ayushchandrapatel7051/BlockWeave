'use client';

import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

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
}
export interface GraphNode { id: string; position: { x: number; y: number }; data: GraphNodeData; }
export interface GraphEdge { id: string; source: string; target: string; color?: string; onPath?: boolean; outsideWindow?: boolean; }
export type GraphLayout = 'force' | 'radial';

// Intro animation timing — formation then path-focus
// FORM_DURATION scales with node count so 20 nodes animate quickly while
// 1000 nodes still get a noticeable-but-bounded stagger (capped at 2.4s).
const FOCUS_START = 2.4;     // when the path-focus fade-out begins
const FOCUS_END = 3.6;       // when non-path nodes have fully faded out
const NON_PATH_MIN = 0;      // off-path nodes vanish entirely when path-focused
const NON_PATH_EDGE_MIN = 0;

const easeOutCubic = (x: number) => 1 - Math.pow(1 - x, 3);
const easeOutBack = (x: number) => {
  const c1 = 1.70158, c3 = c1 + 1;
  return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
};

interface Props {
  nodes: GraphNode[];
  edges: GraphEdge[];
  layout?: GraphLayout;
  showLabels?: boolean;
  onNodeClick?: (node: GraphNode) => void;
}

const COLORS: Record<string, string> = {
  suspect: '#ffaa00', target: '#ffaa00', vasp: '#22d38a',
  mixer: '#ff4050', sanctioned: '#ef4444', intermediary: '#ffb020', unknown: '#ffb020',
};
const NODE_WIDTH: Record<string, number> = {
  suspect: 1.55, target: 1.55, vasp: 1.5, mixer: 1.4, sanctioned: 1.45, intermediary: 1.25, unknown: 1.25,
};

function typeOf(node: GraphNode) { return node.data?.type || 'unknown'; }

function labelOf(node: GraphNode) {
  if (node.data?.label) return node.data.label;
  const addr = node.data?.address;
  if (addr && addr.length > 12) return `${addr.slice(0, 6)}…${addr.slice(-4)}`;
  return addr || node.id;
}

function trunc(label: string) { return label.length > 13 ? `${label.slice(0, 6)}…${label.slice(-4)}` : label; }

// Camera-distance sweet-spot — labels read at ~10–14 units, hide below 8 and
// only show full address when the user zooms in past 7.
const LABEL_FULL_ZOOM = 7;
const LABEL_HIDE_ZOOM = 11;

function hexA(hex: string, alpha: number) {
  const r = parseInt(hex.slice(1, 3), 16), g = parseInt(hex.slice(3, 5), 16), b = parseInt(hex.slice(5, 7), 16);
  return `rgba(${r},${g},${b},${alpha})`;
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

// Lighten (amount > 0) or darken (amount < 0) a hex color toward white/black.
function shade(hex: string, amount: number) {
  const r = parseInt(hex.slice(1, 3), 16);
  const g = parseInt(hex.slice(3, 5), 16);
  const b = parseInt(hex.slice(5, 7), 16);
  const mix = (c: number) => Math.round(amount >= 0 ? c + (255 - c) * amount : c * (1 + amount));
  return `rgb(${mix(r)},${mix(g)},${mix(b)})`;
}

function drawShape(ctx: CanvasRenderingContext2D, type: string, active: boolean) {
  const cx = 128, cy = 128;
  const color = COLORS[type] ?? COLORS.unknown;
  const r = 94;

  // Drop shadow cast by the orb — offset down-right so a dark crescent
  // peeks out behind the sphere and reads as depth
  const drop = ctx.createRadialGradient(cx + 12, cy + 16, r * 0.4, cx + 12, cy + 16, r + 10);
  drop.addColorStop(0, 'rgba(0,0,0,0.5)');
  drop.addColorStop(0.75, 'rgba(0,0,0,0.35)');
  drop.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.fillStyle = drop;
  ctx.beginPath();
  ctx.arc(cx + 12, cy + 16, r + 10, 0, Math.PI * 2);
  ctx.fill();

  // Contact shadow — grounds the orb and sells the 3D float
  const shY = cy + r * 0.88;
  const shadow = ctx.createRadialGradient(cx, shY, 0, cx, shY, 62);
  shadow.addColorStop(0, 'rgba(0,0,0,0.68)');
  shadow.addColorStop(0.55, 'rgba(0,0,0,0.3)');
  shadow.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.save();
  ctx.translate(cx, shY);
  ctx.scale(1, 0.3);
  ctx.translate(-cx, -shY);
  ctx.fillStyle = shadow;
  ctx.beginPath();
  ctx.arc(cx, shY, 62, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();

  // Lit sphere body — key light from top-left, falloff to lower-right
  const body = ctx.createRadialGradient(
    cx - r * 0.4, cy - r * 0.45, r * 0.08,
    cx - r * 0.08, cy - r * 0.05, r * 1.18
  );
  body.addColorStop(0, shade(color, 0.7));
  body.addColorStop(0.25, shade(color, 0.28));
  body.addColorStop(0.55, color);
  body.addColorStop(0.85, shade(color, -0.3));
  body.addColorStop(1, shade(color, -0.52));
  ctx.fillStyle = body;
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.fill();

  // Specular highlight — the glossy spot
  const specX = cx - r * 0.4, specY = cy - r * 0.46;
  const spec = ctx.createRadialGradient(specX, specY, 1, specX, specY, r * 0.42);
  spec.addColorStop(0, `rgba(255,255,255,${active ? 0.95 : 0.75})`);
  spec.addColorStop(0.35, 'rgba(255,255,255,0.16)');
  spec.addColorStop(1, 'rgba(255,255,255,0)');
  ctx.fillStyle = spec;
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.fill();

  // Rim light along the lower-right edge — bounce light, gives roundness
  ctx.save();
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.clip();
  const rimX = cx + r * 0.5, rimY = cy + r * 0.55;
  const rim = ctx.createRadialGradient(rimX, rimY, r * 0.45, rimX, rimY, r * 0.85);
  rim.addColorStop(0, 'rgba(255,255,255,0)');
  rim.addColorStop(1, 'rgba(255,255,255,0.22)');
  ctx.fillStyle = rim;
  ctx.fillRect(cx - r, cy - r, r * 2, r * 2);
  ctx.restore();

  // Crisp silhouette edge
  ctx.strokeStyle = 'rgba(0,0,0,0.35)';
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.arc(cx, cy, r - 1, 0, Math.PI * 2);
  ctx.stroke();

  // Selection ring / suspect halo
  if (active || type === 'suspect') {
    ctx.strokeStyle = active ? '#ffffff' : hexA(color, 0.9);
    ctx.lineWidth = active ? 5 : 3.5;
    ctx.beginPath();
    ctx.arc(cx, cy, r + (active ? 10 : 7), 0, Math.PI * 2);
    ctx.stroke();
  }

  // Draw inner vector icons with a soft drop shadow for depth
  ctx.save();
  ctx.translate(cx, cy);
  ctx.scale(2.2, 2.2);
  ctx.shadowColor = 'rgba(0,0,0,0.45)';
  ctx.shadowBlur = 5;
  ctx.shadowOffsetY = 2;
  ctx.fillStyle = '#ffffff';
  ctx.strokeStyle = '#ffffff';
  ctx.lineWidth = 2.0;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  if (type === 'vasp') {
    // Bank icon
    ctx.beginPath();
    ctx.moveTo(-16, -4);
    ctx.lineTo(0, -18);
    ctx.lineTo(16, -4);
    ctx.closePath();
    ctx.fill();

    ctx.fillRect(-17, -3, 34, 3);
    ctx.fillRect(-18, 12, 36, 4);

    [-12, -2, 8].forEach(colX => {
      ctx.fillRect(colX, 1, 4, 10);
    });
  } else if (type === 'mixer') {
    // Swirl icon
    for (let i = 0; i < 3; i++) {
      ctx.beginPath();
      const startAngle = (i * 2 * Math.PI) / 3;
      for (let t = 0; t <= 1; t += 0.1) {
        const r = 16 * (0.2 + 0.65 * t);
        const angle = startAngle + t * Math.PI * 1.25;
        const px = r * Math.cos(angle);
        const py = r * Math.sin(angle);
        if (t === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.stroke();
    }
  } else {
    // Wallet icon
    const w = 24;
    const h = 17;
    ctx.beginPath();
    roundRectPath(ctx, -w / 2, -h / 2, w, h, 3);
    ctx.stroke();

    ctx.beginPath();
    ctx.moveTo(-w / 2, -3);
    ctx.lineTo(1, -3);
    ctx.stroke();

    ctx.beginPath();
    roundRectPath(ctx, w / 2 - 8, -4, 8, 8, 2);
    ctx.fillStyle = 'rgba(0, 0, 0, 0.4)';
    ctx.fill();
    ctx.stroke();

    ctx.beginPath();
    ctx.arc(w / 2 - 4, 0, 1.4, 0, Math.PI * 2);
    ctx.fillStyle = '#ffffff';
    ctx.fill();
  }
  ctx.restore();
}

let shapeCache: Record<string, [THREE.Texture, THREE.Texture]> | null = null;
function shapeTextures() {
  if (!shapeCache) {
    shapeCache = {};
    for (const type of Object.keys(COLORS)) {
      // Draw at 2× resolution so the sphere shading stays smooth when a
      // node is rendered large (root/suspect boost, hover zoom).
      const draw2x = (active: boolean) => (ctx: CanvasRenderingContext2D) => {
        ctx.scale(2, 2);
        drawShape(ctx, type, active);
      };
      shapeCache[type] = [
        makeTexture(draw2x(false), 512, 512),
        makeTexture(draw2x(true), 512, 512),
      ];
    }
  }
  return shapeCache;
}

let ringCache: Record<string, THREE.Texture> = {};
function ringTexture(type: string) {
  if (!ringCache[type]) {
    ringCache[type] = makeTexture(ctx => {
      const color = COLORS[type] ?? COLORS.unknown;
      ctx.strokeStyle = hexA(color, 0.9);
      ctx.lineWidth = 6;
      ctx.beginPath(); ctx.arc(128, 128, 108, 0, Math.PI * 2); ctx.stroke();
    });
  }
  return ringCache[type];
}

function labelTexture(node: GraphNode) {
  const type = typeOf(node);
  // VASP labels carry the bank name (already short) — show it directly.
  // Everything else uses the shortened 0x12ab…89ef form so the canvas
  // doesn't drown in 42-character addresses at low zoom.
  const isVasp = type === 'vasp';
  const labelText = isVasp ? labelOf(node) : trunc(labelOf(node));
  return makeTexture(ctx => {
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.shadowColor = 'rgba(0,0,0,0.9)'; ctx.shadowBlur = 10;
    ctx.font = '600 44px ui-monospace, "JetBrains Mono", Menlo, monospace';
    ctx.fillStyle = isVasp ? '#9be7c4' : '#dbe4ee';
    ctx.fillText(labelText, 320, 60, 600);
  }, 640, 120);
}

function forcePosition(node: GraphNode) {
  return new THREE.Vector3((node.position.x - 300) / 55, -(node.position.y - 220) / 55, 0);
}

// Compute the world-space bounding box (half-extents) of all node positions,
// with a margin so sprites and their labels aren't clipped at the view edge.
interface GraphBounds { halfWidth: number; halfHeight: number; }
function nodeBounds(nodes: GraphNode[], layoutPositions: Map<string, THREE.Vector3> | null): GraphBounds {
  let maxX = 0, maxY = 0;
  for (const node of nodes) {
    const pos = layoutPositions?.get(node.id) ?? forcePosition(node);
    const ax = Math.abs(pos.x), ay = Math.abs(pos.y);
    if (ax > maxX) maxX = ax;
    if (ay > maxY) maxY = ay;
  }
  return { halfWidth: maxX + 1.1, halfHeight: maxY + 1.1 };
}

// Camera distance needed to fit the graph box inside a 45° FOV viewport with
// `padding` of extra room. Fits the actual box (not a bounding sphere) so
// wide horizontal layouts fill the view instead of shrinking to their corner
// radius with huge empty margins top and bottom.
function cameraDistanceFor(bounds: GraphBounds, aspect: number, padding = 1.12) {
  const vFov = (45 * Math.PI) / 180;
  const halfV = Math.tan(vFov / 2);
  const halfH = halfV * aspect;
  const distV = bounds.halfHeight / halfV;
  const distH = bounds.halfWidth / halfH;
  return Math.max(6, Math.max(distV, distH) * padding);
}

// Radial layout spacing (world units). Rings are sized so adjacent nodes on
// the same ring keep at least RING_ARC of arc length between them.
const RING_ARC = 1.6;
const RING_GAP = 1.7; // radial distance between rings / depth bands

function radialPositions(nodes: GraphNode[], edges: GraphEdge[]) {
  const adjacency = new Map<string, Set<string>>();
  for (const edge of edges) {
    if (!adjacency.has(edge.source)) adjacency.set(edge.source, new Set());
    if (!adjacency.has(edge.target)) adjacency.set(edge.target, new Set());
    adjacency.get(edge.source)!.add(edge.target);
    adjacency.get(edge.target)!.add(edge.source);
  }
  const root = nodes.find(n => n.data?.type === 'suspect') ?? nodes[0];
  const depth = new Map<string, number>([[root.id, 0]]);
  const queue = [root.id];
  while (queue.length) {
    const current = queue.shift()!;
    for (const neighbor of adjacency.get(current) ?? []) {
      if (!depth.has(neighbor)) { depth.set(neighbor, depth.get(current)! + 1); queue.push(neighbor); }
    }
  }

  // Population per depth (root excluded — it sits at the centre).
  const counts = new Map<number, number>();
  for (const node of nodes) {
    if (node.id === root.id) continue;
    const d = depth.get(node.id) ?? 3;
    counts.set(d, (counts.get(d) ?? 0) + 1);
  }

  // Pre-compute rings per depth: capacity grows with circumference, so a
  // dense layer fans out across several concentric rings instead of clumping
  // onto one. Each depth band starts outside the previous band's outermost
  // ring so bands never overlap.
  const ringsByDepth = new Map<number, Array<{ radius: number; capacity: number }>>();
  let outerRadius = 0;
  for (const d of Array.from(counts.keys()).sort((a, b) => a - b)) {
    let remaining = counts.get(d)!;
    let radius = Math.max(outerRadius + RING_GAP, 1.3);
    const rings: Array<{ radius: number; capacity: number }> = [];
    while (remaining > 0) {
      const capacity = Math.min(remaining, Math.max(6, Math.floor((2 * Math.PI * radius) / RING_ARC)));
      rings.push({ radius, capacity });
      remaining -= capacity;
      radius += RING_GAP;
    }
    ringsByDepth.set(d, rings);
    outerRadius = rings[rings.length - 1].radius;
  }

  const counters = new Map<number, number>();
  const positions = new Map<string, THREE.Vector3>([[root.id, new THREE.Vector3(0, 0, 0)]]);
  for (const node of nodes) {
    if (node.id === root.id) continue;
    const d = depth.get(node.id) ?? 3;
    const i = counters.get(d) ?? 0; counters.set(d, i + 1);
    // Locate this node's ring and slot within its depth band.
    const rings = ringsByDepth.get(d)!;
    let ringIndex = 0, indexInRing = i;
    while (ringIndex < rings.length - 1 && indexInRing >= rings[ringIndex].capacity) {
      indexInRing -= rings[ringIndex].capacity;
      ringIndex++;
    }
    const ring = rings[ringIndex];
    const angle = (indexInRing / ring.capacity) * Math.PI * 2 + ringIndex * 0.7 + d * 1.1;
    positions.set(node.id, new THREE.Vector3(
      Math.cos(angle) * ring.radius,
      Math.sin(angle) * ring.radius,
      (i % 3) * 0.22 - 0.22
    ));
  }
  return positions;
}

interface NodeEntry { node: GraphNode; type: string; width: number; base: THREE.Vector3; seed: number; shape: THREE.Sprite; label: THREE.Sprite; labelOffsetY: number; pulse?: THREE.Sprite; active: boolean; onPath: boolean; appearOrder: number; }
interface EdgeEntry { material: THREE.LineBasicMaterial | THREE.LineDashedMaterial; source: string; target: string; baseColor: THREE.Color; onPath: boolean; outsideWindow: boolean; appearOrder: number; }

export default function GraphCanvas({ nodes, edges, layout = 'force', showLabels = true, onNodeClick }: Props) {
  const mountRef = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<{ node: GraphNode; x: number; y: number } | null>(null);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);
  const stateRef = useRef({ hovered: null as string | null, selected: null as string | null });
  const labelsRef = useRef(showLabels);
  const clickRef = useRef(onNodeClick);
  const clockRef = useRef<THREE.Clock | null>(null);
  // Disable path-focus entirely when no node lies on the attribution path —
  // otherwise the focus phase would dim the whole graph.
  const hasPath = nodes.some(n => n.data?.onPath);
  const hasPathRef = useRef(hasPath);
  hasPathRef.current = hasPath;

  // `pathMode` keeps the canvas in path-focused view (off-path nodes/edges hidden).
  // `replayNonce` increments to re-run the intro animation without re-creating the scene.
  const [pathMode, setPathMode] = useState(hasPath);
  const [replayNonce, setReplayNonce] = useState(0);
  const pathModeRef = useRef(hasPath);
  pathModeRef.current = pathMode;
  const instantModeRef = useRef(false);
  labelsRef.current = showLabels;
  clickRef.current = onNodeClick;

  // Keep `pathMode` synced when `hasPath` changes (e.g. timeframe filter or
  // analysis without a VASP path must automatically show the Full graph).
  useEffect(() => {
    if (!hasPath) {
      instantModeRef.current = true;
      setPathMode(false);
    } else {
      instantModeRef.current = false;
      setPathMode(true);
    }
  }, [hasPath]);

  // Reset the animation clock on replay — re-runs the intro animation without
  // re-creating the Three.js scene.
  useEffect(() => {
    clockRef.current = new THREE.Clock();
  }, [replayNonce]);

  useEffect(() => {
    const mount = mountRef.current;
    if (!mount) return;

    const scene = new THREE.Scene();
    const nodeCount = nodes.length;

    // Layout decisions made early so we can fit the camera to the actual
    // node positions rather than guessing. For radial layout this is the
    // in-canvas radial position map; for force it's derived per-node.
    const layoutPositions = layout === 'radial' ? radialPositions(nodes, edges) : null;
    const bounds = nodeBounds(nodes, layoutPositions);
    // Width/aspect read from the actual DOM container — keeps the network
    // centred inside the left graph panel only, not the whole page.
    const containerWidth = mount.clientWidth || 1;
    const containerHeight = mount.clientHeight || 1;
    const aspect = containerWidth / containerHeight;

    // Adaptive node-size factor: dense graphs shrink nodes moderately so
    // 1000+ nodes don't blob into a single glowing mass. Caps at 0.55 so
    // individual nodes remain identifiable.
    const sizeFactor = Math.max(0.55, 1 - Math.log10(Math.max(nodeCount, 1)) * 0.22);
    // Adaptive edge / glow opacity: drop default opacity as the graph grows.
    const edgeFactor = Math.max(0.55, 1 - Math.log10(Math.max(nodeCount, 1)) * 0.12);

    // No scene fog — distance fog fades nodes into the background once the
    // user zooms out past fogFar, which reads as "nodes disappearing".
    const initialDistance = cameraDistanceFor(bounds, aspect);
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
    // Max zoom-out scales with how big the graph actually is — 1000-node
    // graphs let the user pull way back; 20-node graphs cap close in.
    controls.maxDistance = Math.max(35, initialDistance * 1.8);
    controlsRef.current = controls;

    const gridExtent = Math.max(48, Math.max(bounds.halfWidth, bounds.halfHeight) * 2.8);
    const grid = new THREE.GridHelper(gridExtent, 36, 0x1c232a, 0x11161b);
    grid.rotation.x = Math.PI / 2;
    grid.position.z = -0.9;
    scene.add(grid);

    const disposables: Array<{ dispose: () => void }> = [];
    const track = <T extends { dispose: () => void }>(resource: T): T => { disposables.push(resource); return resource; };

    const shapes = shapeTextures();
    const positions = layoutPositions;
    const nodeById = new Map(nodes.map(n => [n.id, n]));

    const neighbors = new Map<string, Set<string>>();
    for (const edge of edges) {
      if (!neighbors.has(edge.source)) neighbors.set(edge.source, new Set());
      if (!neighbors.has(edge.target)) neighbors.set(edge.target, new Set());
      neighbors.get(edge.source)!.add(edge.target);
      neighbors.get(edge.target)!.add(edge.source);
    }

    // BFS outward from the suspect (root) — gives each node an appearOrder in
    // [0, 1] used to stagger the formation animation (root pops first).
    const rootNode = nodes.find(n => n.data?.type === 'suspect') ?? nodes[0];
    const appearOrder = new Map<string, number>();
    {
      const visited = new Set<string>();
      const queue: string[] = rootNode ? [rootNode.id] : [];
      let counter = 0;
      const total = nodes.length || 1;
      while (queue.length && counter < total) {
        const id = queue.shift()!;
        if (visited.has(id)) continue;
        visited.add(id);
        appearOrder.set(id, counter++ / total);
        for (const neighbor of neighbors.get(id) ?? []) {
          if (!visited.has(neighbor)) queue.push(neighbor);
        }
      }
      // Disconnected components appear last
      for (const n of nodes) {
        if (!appearOrder.has(n.id)) appearOrder.set(n.id, 1);
      }
    }

    const nodeEntries: NodeEntry[] = [];
    const shapeSprites: THREE.Sprite[] = [];

    for (const node of nodes) {
      const type = typeOf(node);
      // Node width shrinks with graph density (LOD). Root keeps its full size
      // so the suspect remains visually dominant even when surrounded by 1000
      // intermediaries.
      const isRootNode = type === 'suspect';
      const width = (NODE_WIDTH[type] ?? 1.02) * (isRootNode ? 1 : sizeFactor);
      const base = positions?.get(node.id) ?? forcePosition(node);
      base.z += ((node.id.length % 7) / 7) * 0.5 - 0.25;
      const seed = node.id.split('').reduce((acc, char) => acc + char.charCodeAt(0), 0);
      const onPath = node.data?.onPath ?? false;
      const order = appearOrder.get(node.id) ?? 1;

      const shapeMaterial = track(new THREE.SpriteMaterial({ map: shapes[type][0], transparent: true, opacity: 0, depthTest: false, depthWrite: false }));
      const shape = new THREE.Sprite(shapeMaterial);
      shape.position.copy(base);
      shape.scale.set(0.001, 0.001, 1);
      shape.renderOrder = 2;
      shape.userData = { id: node.id };
      scene.add(shape);
      shapeSprites.push(shape);

      const labelTex = track(labelTexture(node));
      const labelMaterial = track(new THREE.SpriteMaterial({ map: labelTex, transparent: true, opacity: 0, depthTest: false, depthWrite: false }));
      const label = new THREE.Sprite(labelMaterial);
      const labelH = 1.7 * (labelTex.image!.height / 640);
      const labelOffsetY = -(width * 0.6 + labelH / 2);
      label.position.set(base.x, base.y + labelOffsetY, base.z);
      label.scale.set(1.7, labelH, 1);
      label.renderOrder = 3;
      label.visible = false;
      scene.add(label);

      let pulse: THREE.Sprite | undefined;
      if (type === 'suspect' || type === 'mixer') {
        const pulseMaterial = track(new THREE.SpriteMaterial({ map: ringTexture(type), transparent: true, opacity: 0, depthTest: false, depthWrite: false }));
        pulse = new THREE.Sprite(pulseMaterial);
        pulse.position.copy(base);
        pulse.scale.set(0.001, 0.001, 1);
        pulse.renderOrder = 1;
        scene.add(pulse);
      }

      nodeEntries.push({ node, type, width, base, seed, shape, label, labelOffsetY, pulse, active: false, onPath, appearOrder: order });
    }

    const edgeEntries: EdgeEntry[] = [];
    for (const edge of edges) {
      const s = nodeById.get(edge.source);
      const t = nodeById.get(edge.target);
      if (!s || !t) continue;
      const a = positions?.get(edge.source) ?? forcePosition(s);
      const b = positions?.get(edge.target) ?? forcePosition(t);
      const mid = a.clone().add(b).multiplyScalar(0.5);
      const dir = b.clone().sub(a);
      const normal = new THREE.Vector3(-dir.y, dir.x, 0).normalize().multiplyScalar(0.4);
      const control = mid.add(normal);
      const curve = new THREE.QuadraticBezierCurve3(a, control, b);
      const geometry = track(new THREE.BufferGeometry().setFromPoints(curve.getPoints(40)));
      const outsideWindow = edge.outsideWindow === true;
      const baseColor = new THREE.Color(outsideWindow ? '#7a8794' : (edge.color || '#4e5966'));
      const material = outsideWindow
        ? track(new THREE.LineDashedMaterial({ color: baseColor, dashSize: 0.25, gapSize: 0.18, transparent: true, opacity: 0 }))
        : track(new THREE.LineBasicMaterial({ color: baseColor, transparent: true, opacity: 0 }));
      const line = new THREE.Line(geometry, material);
      if (outsideWindow) line.computeLineDistances();
      scene.add(line);
      const onPath = edge.onPath ?? edge.color === '#57c78a';
      const sOrder = appearOrder.get(edge.source) ?? 1;
      const tOrder = appearOrder.get(edge.target) ?? 1;
      edgeEntries.push({ material, source: edge.source, target: edge.target, baseColor, onPath, outsideWindow, appearOrder: Math.max(sOrder, tOrder) });
    }

    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();

    const pick = (): NodeEntry | null => {
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(shapeSprites, false);
      const id = hits[0]?.object.userData?.id as string | undefined;
      return id ? nodeEntries.find(entry => entry.node.id === id) ?? null : null;
    };

    const onPointerMove = (event: PointerEvent) => {
      const rect = renderer.domElement.getBoundingClientRect();
      const px = event.clientX - rect.left;
      const py = event.clientY - rect.top;
      pointer.x = (px / rect.width) * 2 - 1;
      pointer.y = -(py / rect.height) * 2 + 1;
      const hit = pick();
      const newHovered = hit?.node.id ?? null;
      if (newHovered !== stateRef.current.hovered) {
        stateRef.current.hovered = newHovered;
        renderer.domElement.style.cursor = newHovered ? 'pointer' : 'grab';
      }
      if (hit) {
        setHover({ node: hit.node, x: Math.max(0, Math.min(px, rect.width - 215)), y: Math.max(0, Math.min(py, rect.height - 175)) });
      } else {
        setHover(null);
      }
    };

    const onPointerLeave = () => {
      stateRef.current.hovered = null;
      setHover(null);
    };

    const onClick = () => {
      const hit = pick();
      stateRef.current.selected = hit?.node.id ?? null;
      if (hit) clickRef.current?.(hit.node);
    };

    renderer.domElement.addEventListener('pointermove', onPointerMove);
    renderer.domElement.addEventListener('pointerleave', onPointerLeave);
    renderer.domElement.addEventListener('click', onClick);
    renderer.domElement.style.cursor = 'grab';

    const resize = () => {
      const width = mount.clientWidth || 1;
      const height = mount.clientHeight || 1;
      // updateStyle must stay true: with false the canvas keeps its
      // pixel-ratio-scaled attribute size in CSS pixels (2x the container on
      // retina), overflows the panel and clips the right side of the graph.
      renderer.setSize(width, height);
      renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(mount);

    let frame = 0;
    if (!clockRef.current) clockRef.current = new THREE.Clock();
    // Scale stagger window with node count: 20 nodes finish in 1.2s, 1000 in
    // 2.4s. Caps the worst-case visual dump while keeping small graphs snappy.
    const formDuration = Math.min(2.4, 1.2 + Math.log2(Math.max(nodeCount, 2)) * 0.18);
    // Zoom-aware label visibility: hide labels when the camera is too far for
    // them to be readable (proxy: camera distance from origin in world units).
    const showLabelsAt = (distance: number) => {
      if (distance < LABEL_FULL_ZOOM) return 1;          // full label
      if (distance > LABEL_HIDE_ZOOM) return 0;         // hidden
      return 1 - (distance - LABEL_FULL_ZOOM) / (LABEL_HIDE_ZOOM - LABEL_FULL_ZOOM);
    };
    const animate = () => {
      frame = requestAnimationFrame(animate);
      const t = clockRef.current!.getElapsedTime();
      const hoveredId = stateRef.current.hovered;
      const selectedId = stateRef.current.selected;

      // Path-focus dim factor (fades 1 → NON_PATH_MIN over FOCUS_START..FOCUS_END,
      // or snaps immediately when the user clicks Path / Full manually).
      const focusActive = pathModeRef.current && hasPathRef.current;
      const focusT = instantModeRef.current
        ? 1
        : Math.max(0, Math.min(1, (t - FOCUS_START) / (FOCUS_END - FOCUS_START)));
      const camDist = camera.position.length();
      const labelVisibility = labelsRef.current ? showLabelsAt(camDist) : 0;

      for (const entry of nodeEntries) {
        // Formation: each node pops in over 0.45s, staggered by appearOrder
        const startT = entry.appearOrder * formDuration;
        const localT = Math.max(0, Math.min(1, (t - startT) / 0.45));
        const reveal = Math.max(0, easeOutBack(localT));

        if (entry.type !== 'suspect') {
          entry.shape.position.x = entry.base.x + Math.sin(t * 0.45 + entry.seed) * 0.035;
          entry.shape.position.y = entry.base.y + Math.cos(t * 0.35 + entry.seed * 1.3) * 0.035;
        }
        entry.label.position.set(entry.shape.position.x, entry.shape.position.y + entry.labelOffsetY, entry.shape.position.z);

        const active = hoveredId === entry.node.id || selectedId === entry.node.id;
        if (active !== entry.active) {
          entry.active = active;
          entry.shape.material.map = shapes[entry.type][active ? 1 : 0];
        }
        // Suspect (root) gets a static 1.25x scale boost so it always stands
        // out from its neighbours — visual hierarchy.
        const rootBoost = entry.type === 'suspect' ? 1.25 : 1;
        const s = entry.width * reveal * (active ? 1.18 : 1) * rootBoost;
        entry.shape.scale.set(s, s, 1);

        // Path-focus opacity: non-path nodes dim down to NON_PATH_MIN during focus phase
        const focusFactor = focusActive
          ? (entry.onPath ? 1 : Math.max(NON_PATH_MIN, 1 - focusT * (1 - NON_PATH_MIN)))
          : 1;

        let hoverOpacity = 1;
        if (hoveredId) {
          const near = hoveredId === entry.node.id || neighbors.get(hoveredId)?.has(entry.node.id);
          hoverOpacity = near ? 1 : 0.22;
        }

        const opacity = reveal * focusFactor * hoverOpacity;
        entry.shape.material.opacity = opacity;
        entry.label.material.opacity = opacity * 0.9 * labelVisibility;
        // Once opacity has fully faded (focus complete AND off-path), skip rendering entirely.
        // Opacity alone leaves ghost rings on some GPUs; this guarantees they're gone.
        const hidden = focusActive && !entry.onPath && focusT >= 1 && opacity <= 0.01;
        entry.shape.visible = !hidden;
        entry.label.visible = labelVisibility > 0.05 && reveal > 0.1 && !hidden;

        if (entry.pulse) {
          entry.pulse.position.copy(entry.shape.position);
          const phase = (t * 0.45 + (entry.seed % 10) * 0.13) % 1;
          const ps = entry.width * reveal * (1.05 + phase * 1.2);
          entry.pulse.scale.set(ps, ps, 1);
          entry.pulse.material.opacity = 0.5 * (1 - phase) * reveal * focusFactor;
          entry.pulse.visible = !hidden;
        }
      }

      edgeEntries.forEach((edge, index) => {
        const startT = edge.appearOrder * formDuration;
        const localT = Math.max(0, Math.min(1, (t - startT) / 0.5));
        const reveal = easeOutCubic(localT);
        const focusFactor = focusActive
          ? (edge.onPath ? 1 : Math.max(NON_PATH_EDGE_MIN, 1 - focusT * (1 - NON_PATH_EDGE_MIN)))
          : 1;

        const hot = hoveredId === edge.source || hoveredId === edge.target;
        edge.material.color.set(hot ? '#f5a524' : edge.baseColor);
        // Edges are visually subtler at default zoom and pop when hovered —
        // prevents the "everything connects to everything" black-hole look
        // when there are hundreds of edges. `edgeFactor` additionally dims
        // edges proportional to graph size.
        const baseOpacity = hot ? 0.78 : hoveredId ? 0.12 : 0.32;
        const edgeOpacity = baseOpacity * edgeFactor * reveal * focusFactor;
        edge.material.opacity = edgeOpacity;
        // Skip rendering off-path edges once focus completes
        const edgeHidden = focusActive && !edge.onPath && focusT >= 1 && edgeOpacity <= 0.01;
        edge.material.visible = !edgeHidden;
      });

      controls.update();
      renderer.render(scene, camera);
    };
    animate();

    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      renderer.domElement.removeEventListener('pointermove', onPointerMove);
      renderer.domElement.removeEventListener('pointerleave', onPointerLeave);
      renderer.domElement.removeEventListener('click', onClick);
      controls.dispose();
      grid.dispose();
      disposables.forEach(resource => resource.dispose());
      renderer.dispose();
      cameraRef.current = null;
      controlsRef.current = null;
      if (renderer.domElement.parentElement === mount) mount.removeChild(renderer.domElement);
    };
  }, [nodes, edges, layout]);

  const zoom = (factor: number) => {
    const cam = cameraRef.current, controls = controlsRef.current;
    if (!cam || !controls) return;
    cam.position.sub(controls.target).multiplyScalar(factor).add(controls.target);
    controls.update();
  };
  const fitCamera = (targetPathOnly: boolean) => {
    const cam = cameraRef.current, controls = controlsRef.current;
    if (!cam || !controls) return;
    const positions = layout === 'radial' ? radialPositions(nodes, edges) : null;
    const subset = targetPathOnly ? nodes.filter(n => n.data?.onPath) : nodes;
    const fitNodes = subset.length > 0 ? subset : nodes;
    const bounds = nodeBounds(fitNodes, positions);
    const aspect = cam.aspect || 1;
    const dist = cameraDistanceFor(bounds, aspect);
    // Center camera on the subset's midpoint when viewing Path mode
    let cx = 0, cy = 0;
    if (targetPathOnly && fitNodes.length > 0) {
      let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
      for (const n of fitNodes) {
        const p = positions?.get(n.id) ?? forcePosition(n);
        if (p.x < minX) minX = p.x;
        if (p.x > maxX) maxX = p.x;
        if (p.y < minY) minY = p.y;
        if (p.y > maxY) maxY = p.y;
      }
      if (Number.isFinite(minX)) {
        cx = (minX + maxX) / 2;
        cy = (minY + maxY) / 2;
      }
    }
    cam.position.set(cx, cy, dist);
    controls.target.set(cx, cy, 0);
    cam.lookAt(cx, cy, 0);
    controls.update();
  };
  const resetView = () => fitCamera(pathMode && hasPath);

  const switchMode = (toPath: boolean) => {
    if (toPath && !hasPath) return;
    instantModeRef.current = true;
    pathModeRef.current = toPath;
    setPathMode(toPath);
    fitCamera(toPath);
  };

  const hovered = hover?.node;
  const type = hovered ? typeOf(hovered) : 'unknown';
  const color = COLORS[type] ?? COLORS.unknown;

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%', minHeight: 400 }}>
      <div ref={mountRef} style={{ width: '100%', height: '100%' }} />

      <div style={{ position: 'absolute', left: 12, top: 12, display: 'flex', gap: 4, padding: 4, background: 'rgba(15,19,23,.9)', border: '1px solid var(--line)', borderRadius: 5 }}>
        <button
          className={`mini-button ${pathMode && hasPath ? 'active' : ''}`}
          onClick={() => switchMode(true)}
          disabled={!hasPath}
          title={hasPath ? 'Focus on VASP attribution path' : 'No VASP attribution path found'}
          style={!hasPath ? { opacity: 0.45, cursor: 'not-allowed' } : undefined}
        >
          Path
        </button>
        <button
          className={`mini-button ${!(pathMode && hasPath) ? 'active' : ''}`}
          onClick={() => switchMode(false)}
          title="Show full traced wallet network"
        >
          Full
        </button>
        <button
          className="mini-button"
          aria-label="Replay intro animation"
          title="Replay intro animation"
          onClick={() => { instantModeRef.current = false; setReplayNonce(n => n + 1); }}
        >
          ↻
        </button>
        <button className="mini-button" aria-label="Zoom in" onClick={() => zoom(0.78)}>+</button>
        <button className="mini-button" aria-label="Zoom out" onClick={() => zoom(1.28)}>−</button>
        <button className="mini-button" aria-label="Reset view" onClick={resetView}>⌖</button>
      </div>

      <div style={{ position: 'absolute', left: 12, bottom: 14, display: 'flex', gap: 12, alignItems: 'center', padding: '7px 10px', background: 'rgba(15,19,23,.92)', border: '1px solid var(--line)', borderRadius: 5, fontSize: 10, color: 'var(--ink-2)' }}>
        <span><i style={{ display: 'inline-block', width: 9, height: 9, borderRadius: '50%', background: '#f5a524', marginRight: 5, verticalAlign: 'middle' }} />Target</span>
        <span><i style={{ display: 'inline-block', width: 9, height: 9, borderRadius: '50%', background: '#0a0d10', border: '1.5px solid #7a8794', marginRight: 5, verticalAlign: 'middle' }} />Wallet</span>
        <span><i style={{ display: 'inline-block', width: 8, height: 8, background: '#0a0d10', border: '1.5px solid #ef4c4c', transform: 'rotate(45deg)', marginRight: 5, verticalAlign: 'middle' }} />Threat / Mixer</span>
        <span><i style={{ display: 'inline-block', width: 9, height: 9, borderRadius: 2, background: '#0a0d10', border: '1.5px solid #22d38a', marginRight: 5, verticalAlign: 'middle' }} />VASP</span>
      </div>

      {hovered && hover && (() => {
        const nodeRisk = hovered.data?.risk;
        const riskTone = nodeRisk === undefined
          ? '#7a8794'
          : nodeRisk >= 80 ? '#ff4050' : nodeRisk >= 60 ? '#f5a524' : nodeRisk >= 40 ? '#eab308' : '#22d38a';
        const badgeColor = hovered.data?.isSanctioned ? '#ff4050' : color;
        return (
          <div style={{ position: 'absolute', left: hover.x + 14, top: hover.y + 14, width: 230, padding: 10, color: '#e6ebf1', background: 'rgba(15,19,23,.97)', border: `1px solid ${hovered.data?.isSanctioned ? 'rgba(255,64,80,.6)' : '#2d3844'}`, borderRadius: 5, fontSize: 11, pointerEvents: 'none', zIndex: 5 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, color: badgeColor, letterSpacing: '.08em' }}>
              <span style={{ width: 7, height: 7, borderRadius: '50%', background: badgeColor, display: 'inline-block' }} />
              {hovered.data?.isSanctioned ? (hovered.data?.sanctionType ? `THREAT · ${hovered.data.sanctionType.toUpperCase()}` : 'SANCTIONED / EXPLOITER') : type.toUpperCase()}
            </div>
            {hovered.data?.entityName && (
              <div style={{ marginTop: 4, fontWeight: 600, color: '#f3f6fa', fontSize: 11 }}>{hovered.data.entityName}</div>
            )}
            <div className="mono" style={{ margin: '6px 0', color: '#b6c0cc', fontSize: 10, overflowWrap: 'anywhere' }}>{hovered.data?.address || hovered.data?.label || hovered.id}</div>
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span>Risk score</span>
              <strong style={{ color: riskTone }}>{nodeRisk !== undefined ? `${nodeRisk}/100` : 'Unscored'}</strong>
            </div>
            {hovered.data?.confidence !== undefined && <div style={{ display: 'flex', justifyContent: 'space-between' }}><span>Attribution conf.</span><strong>{hovered.data.confidence}%</strong></div>}
            {hovered.data?.balance !== undefined && (
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span>Balance</span>
                <strong>{Number(hovered.data.balance).toFixed(4)} ETH</strong>
              </div>
            )}
          </div>
        );
      })()}
    </div>
  );
}
