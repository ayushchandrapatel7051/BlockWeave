'use client';

import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent } from 'react';
import { Building2, Layers } from 'lucide-react';
import { ExplorerControls, useExplorerWheel } from '@/components/layout/ExplorerControls';
import { formatVolume, riskLevels, summarize, type MapLayer, type MapProvider, type MapView } from './map-data';
import landRings from './land.json';
import styles from './page.module.css';

type Point = { x: number; y: number };
type Marker = Point & { entries: MapProvider[] };

const origin: Point = { x: 0, y: 0 };
const layerLabels = { risk: 'Risk', volume: 'Volume', density: 'Density' };
const tau = Math.PI * 2;
const latitudeCenter = 11;
const clusterDistance = 34;

export default function ProviderCanvas({
  entries, selectedKeys, view, layer, setLayer, onSelect,
}: {
  entries: MapProvider[];
  selectedKeys: Set<string>;
  view: MapView;
  layer: MapLayer;
  setLayer: (layer: MapLayer) => void;
  onSelect: (entries: MapProvider[]) => void;
}) {
  const sample = view === 'sample';
  const layers: MapLayer[] = sample ? ['risk', 'volume', 'density'] : view === 'trace' ? ['volume', 'density'] : [];
  const viewportRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const drag = useRef<Point | null>(null);
  const [{ width, height }, setSize] = useState({ width: 0, height: 0 });
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState(origin);
  const [dragging, setDragging] = useState(false);

  useEffect(() => {
    if (!viewportRef.current) return;
    const observer = new ResizeObserver(([entry]) => {
      setSize({ width: entry.contentRect.width, height: entry.contentRect.height });
    });
    observer.observe(viewportRef.current);
    return () => observer.disconnect();
  }, []);

  const project = useCallback((lat: number, lng: number): Point => {
    const scale = Math.min((width - 28) / 360, (height - 44) / 146) * zoom;
    return { x: width / 2 + lng * scale + pan.x, y: height / 2 + (latitudeCenter - lat) * scale + pan.y };
  }, [width, height, pan, zoom]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext('2d');
    if (!canvas || !ctx || width <= 28 || height <= 44) return;
    const pixelRatio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * pixelRatio);
    canvas.height = Math.round(height * pixelRatio);
    ctx.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);

    function pathBetween(start: Point, end: Point) {
      ctx!.moveTo(start.x, start.y);
      ctx!.lineTo(end.x, end.y);
    }

    ctx.lineWidth = 1;
    ctx.strokeStyle = '#212a33';
    ctx.beginPath();
    for (let lng = -180; lng <= 180; lng += 30) pathBetween(project(84, lng), project(-59, lng));
    for (let lat = -60; lat <= 80; lat += 20) pathBetween(project(lat, -180), project(lat, 180));
    ctx.stroke();

    ctx.beginPath();
    for (const ring of landRings) {
      // Keep the inhabited-world projection centered in the panel.
      if (ring.some(([, lat]) => lat < -82)) continue;
      const [first, ...points] = ring;
      const start = project(first[1], first[0]);
      ctx.moveTo(start.x, start.y);
      for (const [lng, lat] of points) {
        const point = project(lat, lng);
        ctx.lineTo(point.x, point.y);
      }
      ctx.closePath();
    }
    const fill = ctx.createLinearGradient(0, 0, 0, height);
    fill.addColorStop(0, '#283945');
    fill.addColorStop(1, '#19252e');
    ctx.fillStyle = fill;
    ctx.strokeStyle = '#3d515e';
    ctx.fill('evenodd');
    ctx.stroke();

    if (width >= 580 && zoom <= 1.4) {
      ctx.font = '10px system-ui, sans-serif';
      ctx.fillStyle = '#8296a3';
      ctx.textAlign = 'center';
      for (const [label, lat, lng] of [
        ['PACIFIC OCEAN', -15, -125], ['ATLANTIC OCEAN', -17, -31], ['INDIAN OCEAN', -28, 79],
      ] as const) {
        const point = project(lat, lng);
        ctx.fillText(label, point.x, point.y);
      }
    }
  }, [width, height, project, zoom]);

  const markers = useMemo(() => {
    const clusters: Marker[] = [];
    for (const entry of entries) {
      if (!entry.location) continue;
      const point = project(entry.location.lat, entry.location.lng);
      const cluster = clusters.find(marker => Math.hypot(marker.x - point.x, marker.y - point.y) < clusterDistance);
      if (cluster) {
        const count = cluster.entries.length;
        cluster.x = (cluster.x * count + point.x) / (count + 1);
        cluster.y = (cluster.y * count + point.y) / (count + 1);
        cluster.entries.push(entry);
      } else {
        clusters.push({ ...point, entries: [entry] });
      }
    }
    return clusters;
  }, [entries, project]);

  const scaleValues = markers.map(marker => layer === 'density' ? marker.entries.length : summarize(marker.entries, sample).volume);
  const maxScale = Math.max(1, ...scaleValues);

  const updateZoom = useCallback((value: number) => {
    setZoom(Math.max(1, Math.min(4, value)));
  }, []);
  useExplorerWheel(canvasRef, zoom, updateZoom);

  function endDrag() {
    drag.current = null;
    setDragging(false);
  }

  function panFrom(event: PointerEvent<HTMLCanvasElement>) {
    if (event.button !== 0) return;
    drag.current = { x: event.clientX - pan.x, y: event.clientY - pan.y };
    event.currentTarget.setPointerCapture(event.pointerId);
    setDragging(true);
  }

  function movePan(event: PointerEvent<HTMLCanvasElement>) {
    if (!drag.current) return;
    const maxX = width * zoom * 0.45;
    const maxY = height * zoom * 0.45;
    setPan({
      x: Math.max(-maxX, Math.min(maxX, event.clientX - drag.current.x)),
      y: Math.max(-maxY, Math.min(maxY, event.clientY - drag.current.y)),
    });
  }

  const mappedCount = entries.filter(entry => entry.location).length;

  return (
    <section className={`panel explorer-stage ${styles.stage}`} aria-labelledby="map-title">
      <div className={`explorer-bar ${styles.mapBar}`}>
        <div>
          <h2 id="map-title">Provider geography</h2>
          <p>{mappedCount} of {entries.length} providers mapped</p>
        </div>
        <ExplorerControls zoom={zoom} step={0.25} onZoom={updateZoom} onReset={() => { setZoom(1); setPan(origin); }}>
          {layers.length > 0 && <div className={styles.segment} role="group" aria-label="Map layer">
            <Layers size={14} className={styles.layerIcon} aria-hidden="true" />
            {layers.map(option => <button key={option} type="button" aria-pressed={layer === option} onClick={() => setLayer(option)}>{layerLabels[option]}</button>)}
          </div>}
        </ExplorerControls>
      </div>
      <div className={styles.viewport} ref={viewportRef}>
        <canvas
          ref={canvasRef}
          className={styles.canvas}
          data-dragging={dragging}
          aria-hidden="true"
          onPointerDown={panFrom}
          onPointerMove={movePan}
          onPointerUp={endDrag}
          onPointerCancel={endDrag}
          onLostPointerCapture={endDrag}
        />
        {markers.map((marker, index) => {
          if (marker.x < 0 || marker.x > width || marker.y < 0 || marker.y > height) return null;

          const names = marker.entries.map(entry => entry.name).join(', ');
          const count = marker.entries.length;
          const location = marker.entries[0].location;
          const place = location?.city ?? location?.country;
          const highestRisk = marker.entries.reduce((rank, entry) => Math.max(rank, entry.risk ? riskLevels[entry.risk].rank : 0), 0);
          const riskColor = highestRisk >= 3 ? riskLevels.high.color : highestRisk === 2 ? riskLevels.medium.color : riskLevels.low.color;
          const color = layer === 'risk' ? riskColor : layer === 'volume' ? '#6cc9ed' : '#baa5f7';
          const size = layer === 'risk' ? (count > 1 ? 32 : 20) : 20 + Math.sqrt(scaleValues[index] / maxScale) * 16;
          const active = marker.entries.some(entry => selectedKeys.has(entry.key));
          const detail = layer === 'volume' ? formatVolume(scaleValues[index], sample) : layer === 'density' && count > 1 ? `${count} providers` : place;
          return (
            <button
              type="button"
              key={marker.entries.map(entry => entry.key).join('|')}
              className={styles.marker}
              aria-label={count > 1 ? `${count} providers: ${names}` : `${names}, ${place}`}
              aria-pressed={active}
              data-group={count > 1}
              onClick={() => onSelect(marker.entries)}
              style={{ left: marker.x, top: marker.y, '--marker-color': color, '--marker-size': `${size}px` } as CSSProperties}
            >
              <span className={styles.markerDot}>{count > 1 ? count : <Building2 size={12} aria-hidden="true" />}</span>
              <span className={styles.markerLabel} aria-hidden="true"><strong>{names}</strong><small>{detail}</small></span>
            </button>
          );
        })}
        {mappedCount === 0 && <p className={styles.mapEmpty}>{entries.length ? 'No providers in this view have a mapped location.' : 'No providers match this view.'}</p>}
      </div>
      <div className="explorer-legend">
        {layer === 'risk' ? [
          <span key="low"><i style={{ background: riskLevels.low.color }} /> Low</span>,
          <span key="medium"><i style={{ background: riskLevels.medium.color }} /> Medium</span>,
          <span key="high"><i style={{ background: riskLevels.high.color }} /> High / critical</span>,
          <span key="group">Clusters use the highest sample risk</span>,
        ] : (
          <span><i style={{ background: layer === 'volume' ? '#6cc9ed' : '#baa5f7' }} /> {layer === 'volume'
            ? `Larger markers show more ${sample ? 'sample USD volume' : 'ETH in the trace'}`
            : 'Larger markers show more providers'}</span>
        )}
        <span className="explorer-legend-end mono">Natural Earth basemap</span>
      </div>
    </section>
  );
}
