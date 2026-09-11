'use client';

import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

export interface GraphNodeData {
  address?: string;
  type?: 'suspect' | 'vasp' | 'mixer' | 'intermediary' | 'unknown';
  balance?: number;
  risk?: number;
  confidence?: number;
  label?: string;
  onPath?: boolean;
}
export interface GraphNode { id: string; position: { x: number; y: number }; data: GraphNodeData; }
export interface GraphEdge { id: string; source: string; target: string; color?: string; onPath?: boolean; }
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
  mixer: '#ff4050', intermediary: '#ffb020', unknown: '#ffb020',
};
const NODE_WIDTH: Record<string, number> = {
  suspect: 1.32, target: 1.32, vasp: 1.32, mixer: 1.12, intermediary: 1.02, unknown: 1.02,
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

function drawShape(ctx: CanvasRenderingContext2D, type: string, active: boolean) {
  const cx = 128, cy = 128;
  const color = COLORS[type] ?? COLORS.unknown;
  const glowAlpha = active ? 0.65 : type === 'suspect' || type === 'mixer' ? 0.42 : 0.32;
  const glowRadius = type === 'suspect' ? 124 : 105;

  // Atmospheric diffused outer aura
  const glow = ctx.createRadialGradient(cx, cy, 16, cx, cy, glowRadius);
  glow.addColorStop(0, hexA(color, glowAlpha));
  glow.addColorStop(0.35, hexA(color, glowAlpha * 0.45));
  glow.addColorStop(0.7, hexA(color, glowAlpha * 0.12));
  glow.addColorStop(1, hexA(color, 0));
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, 256, 256);

  // Ethereal Translucent Luminous Nebula Body
  const sphereRadius = type === 'suspect' ? 52 : 46;
  const sphereGrad = ctx.createRadialGradient(
    cx - sphereRadius * 0.32,
    cy - sphereRadius * 0.32,
    sphereRadius * 0.05,
    cx,
    cy,
    sphereRadius
  );
  sphereGrad.addColorStop(0, 'rgba(255, 255, 255, 0.95)');
  sphereGrad.addColorStop(0.18, hexA(color, 0.85));
  sphereGrad.addColorStop(0.5, hexA(color, 0.55));
  sphereGrad.addColorStop(0.82, hexA(color, 0.25));
  sphereGrad.addColorStop(1.0, hexA(color, 0.08));

  ctx.fillStyle = sphereGrad;
  ctx.beginPath();
  ctx.arc(cx, cy, sphereRadius, 0, Math.PI * 2);
  ctx.fill();

  // Inner Frosted Core
  const innerCore = ctx.createRadialGradient(cx, cy, 0, cx, cy, sphereRadius * 0.75);
  innerCore.addColorStop(0, 'rgba(255, 255, 255, 0.35)');
  innerCore.addColorStop(0.5, hexA(color, 0.22));
  innerCore.addColorStop(1, hexA(color, 0.0));
  ctx.fillStyle = innerCore;
  ctx.beginPath();
  ctx.arc(cx, cy, sphereRadius * 0.75, 0, Math.PI * 2);
  ctx.fill();

  // Soft Rim
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.55)';
  ctx.lineWidth = 1.8;
  ctx.stroke();

  // Selection ring / suspect halo
  if (active || type === 'suspect') {
    ctx.strokeStyle = active ? '#ffffff' : hexA(color, 0.9);
    ctx.lineWidth = active ? 4 : 2.5;
    ctx.beginPath();
    ctx.arc(cx, cy, sphereRadius + (active ? 7 : 5), 0, Math.PI * 2);
    ctx.stroke();
  }

  // Draw inner vector icons
  ctx.fillStyle = '#ffffff';
  ctx.strokeStyle = '#ffffff';
  ctx.lineWidth = 2.0;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  if (type === 'vasp') {
    // Bank icon
    ctx.beginPath();
    ctx.moveTo(cx - 16, cy - 4);
    ctx.lineTo(cx, cy - 18);
    ctx.lineTo(cx + 16, cy - 4);
    ctx.closePath();
    ctx.fill();

    ctx.fillRect(cx - 17, cy - 3, 34, 3);
    ctx.fillRect(cx - 18, cy + 12, 36, 4);

    [-12, -2, 8].forEach(colX => {
      ctx.fillRect(cx + colX, cy + 1, 4, 10);
    });
  } else if (type === 'mixer') {
    // Swirl icon
    for (let i = 0; i < 3; i++) {
      ctx.beginPath();
      const startAngle = (i * 2 * Math.PI) / 3;
      for (let t = 0; t <= 1; t += 0.1) {
        const r = 16 * (0.2 + 0.65 * t);
        const angle = startAngle + t * Math.PI * 1.25;
        const px = cx + r * Math.cos(angle);
        const py = cy + r * Math.sin(angle);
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
    roundRectPath(ctx, cx - w / 2, cy - h / 2, w, h, 3);
    ctx.stroke();

    ctx.beginPath();
    ctx.moveTo(cx - w / 2, cy - 3);
    ctx.lineTo(cx + 1, cy - 3);
    ctx.stroke();

    ctx.beginPath();
    roundRectPath(ctx, cx + w / 2 - 8, cy - 4, 8, 8, 2);
    ctx.fillStyle = 'rgba(0, 0, 0, 0.4)';
    ctx.fill();
    ctx.stroke();

    ctx.beginPath();
    ctx.arc(cx + w / 2 - 4, cy, 1.4, 0, Math.PI * 2);
    ctx.fillStyle = '#ffffff';
    ctx.fill();
  }
}

let shapeCache: Record<string, [THREE.Texture, THREE.Texture]> | null = null;
function shapeTextures() {
  if (!shapeCache) {
    shapeCache = {};
    for (const type of Object.keys(COLORS)) {
      shapeCache[type] = [
        makeTexture(ctx => drawShape(ctx, type, false)),
        makeTexture(ctx => drawShape(ctx, type, true)),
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
      ctx.beginPath(); ctx.arc(128, 128, 64, 0, Math.PI * 2); ctx.stroke();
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

// Pixel → world scale used by forcePosition. Defined here so the camera
// math can reason about the same conversion the sprites use.
const PX_PER_WORLD = 55;

// Compute the bounding radius (in world units) of all node positions, with a
// small node-sprite margin so sprites aren't clipped at the edge of view.
function nodeBoundsRadius(nodes: GraphNode[], layoutPositions: Map<string, THREE.Vector3> | null) {
  let maxR = 0;
  for (const node of nodes) {
    const pos = layoutPositions?.get(node.id) ?? forcePosition(node);
    const r = Math.sqrt(pos.x * pos.x + pos.y * pos.y);
    if (r > maxR) maxR = r;
  }
  return maxR + 0.6; // half-sprite margin
}

// Camera distance needed to fit a sphere of radius `r` inside a 45° FOV with
// `padding` of extra room around it. With aspect < 1 (tall container) the
// vertical FOV is the binding constraint.
function cameraDistanceFor(radius: number, aspect: number, padding = 1.18) {
  const vFov = (45 * Math.PI) / 180;
  // Vertical fit
  const distV = radius / Math.tan(vFov / 2);
  // Horizontal fit — wider aspect = larger distance (never shrinks below vertical)
  const hFov = 2 * Math.atan(Math.tan(vFov / 2) * aspect);
  const distH = aspect >= 1 ? radius / Math.tan(hFov / 2) : 0;
  const distance = Math.max(distV, distH) * padding;
  return Math.max(6, distance);
}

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
  const counters = new Map<number, number>();
  const positions = new Map<string, THREE.Vector3>();
  for (const node of nodes) {
    if (node.id === root.id) { positions.set(node.id, new THREE.Vector3(0, 0, 0)); continue; }
    const d = depth.get(node.id) ?? 3;
    const i = counters.get(d) ?? 0; counters.set(d, i + 1);
    const radius = 1.05 + d * 1.15;
    const angle = i * 2.399963 + d * 1.1;
    positions.set(node.id, new THREE.Vector3(Math.cos(angle) * radius, Math.sin(angle) * radius, (i % 3) * 0.22 - 0.22));
  }
  return positions;
}

interface NodeEntry { node: GraphNode; type: string; width: number; base: THREE.Vector3; seed: number; shape: THREE.Sprite; label: THREE.Sprite; labelOffsetY: number; pulse?: THREE.Sprite; active: boolean; onPath: boolean; appearOrder: number; }
interface EdgeEntry { material: THREE.LineBasicMaterial; source: string; target: string; baseColor: THREE.Color; onPath: boolean; appearOrder: number; }

export default function GraphCanvas({ nodes, edges, layout = 'force', showLabels = true, onNodeClick }: Props) {
  const mountRef = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<{ node: GraphNode; x: number; y: number } | null>(null);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);
  const stateRef = useRef({ hovered: null as string | null, selected: null as string | null });
  const labelsRef = useRef(showLabels);
  const clickRef = useRef(onNodeClick);
  const clockRef = useRef<THREE.Clock | null>(null);
  // `pathMode` keeps the canvas in path-focused view (off-path nodes/edges dimmed).
  // `replayNonce` increments to re-run the intro animation without re-creating the scene.
  const [pathMode, setPathMode] = useState(true);
  const [replayNonce, setReplayNonce] = useState(0);
  const pathModeRef = useRef(true);
  pathModeRef.current = pathMode;
  // Disable path-focus entirely when no node lies on the attribution path —
  // otherwise the focus phase would dim the whole graph.
  const hasPath = nodes.some(n => n.data?.onPath);
  labelsRef.current = showLabels;
  clickRef.current = onNodeClick;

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
    const boundsRadius = nodeBoundsRadius(nodes, layoutPositions);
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

    const initialDistance = cameraDistanceFor(boundsRadius, aspect);
    const fogNear = Math.max(initialDistance - 4, 2);
    const fogFar = initialDistance + 22;
    scene.fog = new THREE.Fog(0x0a0d10, fogNear, fogFar);
    const camera = new THREE.PerspectiveCamera(45, aspect, 0.1, 200);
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

    const grid = new THREE.GridHelper(Math.max(48, boundsRadius * PX_PER_WORLD * 1.4), 36, 0x1c232a, 0x11161b);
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
      const baseColor = new THREE.Color(edge.color || '#4e5966');
      const material = track(new THREE.LineBasicMaterial({ color: baseColor, transparent: true, opacity: 0 }));
      const line = new THREE.Line(geometry, material);
      scene.add(line);
      const onPath = edge.onPath ?? edge.color === '#57c78a';
      const sOrder = appearOrder.get(edge.source) ?? 1;
      const tOrder = appearOrder.get(edge.target) ?? 1;
      edgeEntries.push({ material, source: edge.source, target: edge.target, baseColor, onPath, appearOrder: Math.max(sOrder, tOrder) });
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
      renderer.setSize(width, height, false);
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

      // Path-focus dim factor (fades 1 → NON_PATH_MIN over FOCUS_START..FOCUS_END)
      const focusT = Math.max(0, Math.min(1, (t - FOCUS_START) / (FOCUS_END - FOCUS_START)));
      const focusActive = pathModeRef.current;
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
  const resetView = () => {
    const cam = cameraRef.current, controls = controlsRef.current;
    if (!cam || !controls) return;
    // Refit the camera using the actual node bounding box and the current
    // container aspect. Centers the network back inside the left panel.
    const positions = layout === 'radial' ? radialPositions(nodes, edges) : null;
    const boundsRadius = nodeBoundsRadius(nodes, positions);
    const aspect = cam.aspect || 1;
    const resetDistance = cameraDistanceFor(boundsRadius, aspect);
    cam.position.set(0, 0, resetDistance);
    cam.lookAt(0, 0, 0);
    controls.target.set(0, 0, 0);
    controls.update();
  };

  const hovered = hover?.node;
  const type = hovered ? typeOf(hovered) : 'unknown';
  const color = COLORS[type] ?? COLORS.unknown;

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%', minHeight: 400 }}>
      <div ref={mountRef} style={{ width: '100%', height: '100%' }} />

      <div style={{ position: 'absolute', left: 12, top: 12, display: 'flex', gap: 4, padding: 4, background: 'rgba(15,19,23,.9)', border: '1px solid var(--line)', borderRadius: 5 }}>
        <button className={`mini-button ${pathMode ? 'active' : ''}`} onClick={() => setPathMode(true)} disabled={!hasPath}>Path</button>
        <button className={`mini-button ${!pathMode ? 'active' : ''}`} onClick={() => setPathMode(false)}>Full</button>
        <button className="mini-button" aria-label="Replay intro animation" title="Replay intro animation" onClick={() => setReplayNonce(n => n + 1)}>↻</button>
        <button className="mini-button" aria-label="Zoom in" onClick={() => zoom(0.78)}>+</button>
        <button className="mini-button" aria-label="Zoom out" onClick={() => zoom(1.28)}>−</button>
        <button className="mini-button" aria-label="Reset view" onClick={resetView}>⌖</button>
      </div>

      <div style={{ position: 'absolute', left: 12, bottom: 12, display: 'flex', gap: 12, alignItems: 'center', padding: '7px 10px', background: 'rgba(15,19,23,.9)', border: '1px solid var(--line)', borderRadius: 5, fontSize: 10, color: 'var(--ink-2)' }}>
        <span><i style={{ display: 'inline-block', width: 9, height: 9, borderRadius: '50%', background: '#f5a524', marginRight: 5, verticalAlign: 'middle' }} />Target</span>
        <span><i style={{ display: 'inline-block', width: 9, height: 9, borderRadius: '50%', background: '#0a0d10', border: '1.5px solid #7a8794', marginRight: 5, verticalAlign: 'middle' }} />Wallet</span>
        <span><i style={{ display: 'inline-block', width: 8, height: 8, background: '#0a0d10', border: '1.5px solid #ef4c4c', transform: 'rotate(45deg)', marginRight: 5, verticalAlign: 'middle' }} />Mixer</span>
        <span><i style={{ display: 'inline-block', width: 9, height: 9, borderRadius: 2, background: '#0a0d10', border: '1.5px solid #6ba3ff', marginRight: 5, verticalAlign: 'middle' }} />VASP</span>
      </div>

      {hovered && hover && (
        <div style={{ position: 'absolute', left: hover.x + 14, top: hover.y + 14, width: 200, padding: 10, color: '#e6ebf1', background: 'rgba(15,19,23,.97)', border: '1px solid #2d3844', borderRadius: 5, fontSize: 11, pointerEvents: 'none', zIndex: 5 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, color, letterSpacing: '.08em' }}>
            <span style={{ width: 7, height: 7, borderRadius: '50%', background: color, display: 'inline-block' }} />
            {type.toUpperCase()}
          </div>
          <div className="mono" style={{ margin: '7px 0', color: '#b6c0cc', fontSize: 10, overflowWrap: 'anywhere' }}>{hovered.data?.address || hovered.data?.label || hovered.id}</div>
          <div style={{ display: 'flex', justifyContent: 'space-between' }}><span>Risk score</span><strong style={{ color }}>{hovered.data?.risk ?? 0}</strong></div>
          {hovered.data?.confidence !== undefined && <div style={{ display: 'flex', justifyContent: 'space-between' }}><span>Confidence</span><strong>{hovered.data.confidence}%</strong></div>}
          <div style={{ display: 'flex', justifyContent: 'space-between' }}><span>Balance</span><strong>{hovered.data?.balance ?? 0} ETH</strong></div>
        </div>
      )}
    </div>
  );
}
