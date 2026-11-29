'use client';

import { useEffect, useRef, useState } from 'react';
import { MapPin, Globe, ZoomIn, ZoomOut, Maximize2, Eye, EyeOff, Layers } from 'lucide-react';

type VASPLocation = {
  id: string;
  name: string;
  country: string;
  city: string;
  lat: number;
  lng: number;
  riskLevel: 'low' | 'medium' | 'high' | 'critical';
  transactions: number;
  volume: number;
};

export default function MapPage() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [zoom, setZoom] = useState(1.8);
  const [pan, setPan] = useState({ x: 400, y: 250 });
  const [selectedVASP, setSelectedVASP] = useState<VASPLocation | null>(null);
  const [showHeatmap, setShowHeatmap] = useState(true);
  const [isDragging, setIsDragging] = useState(false);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0 });
  const [hoveredVASP, setHoveredVASP] = useState<VASPLocation | null>(null);

  const vasps: VASPLocation[] = [
    { id: '1', name: 'Binance', country: 'Malta', city: 'Valletta', lat: 35.9, lng: 14.5, riskLevel: 'low', transactions: 15420, volume: 234.5 },
    { id: '2', name: 'Coinbase', country: 'United States', city: 'San Francisco', lat: 37.77, lng: -122.41, riskLevel: 'low', transactions: 12300, volume: 189.2 },
    { id: '3', name: 'Garantex', country: 'Russia', city: 'Moscow', lat: 55.75, lng: 37.62, riskLevel: 'high', transactions: 3450, volume: 78.4 },
    { id: '4', name: 'Huobi', country: 'Singapore', city: 'Singapore', lat: 1.35, lng: 103.82, riskLevel: 'medium', transactions: 8900, volume: 156.7 },
    { id: '5', name: 'Kraken', country: 'United States', city: 'San Francisco', lat: 37.78, lng: -122.39, riskLevel: 'low', transactions: 7800, volume: 134.2 },
    { id: '6', name: 'KuCoin', country: 'Seychelles', city: 'Victoria', lat: -4.62, lng: 55.45, riskLevel: 'medium', transactions: 6200, volume: 98.3 },
    { id: '7', name: 'WazirX', country: 'India', city: 'Mumbai', lat: 19.08, lng: 72.88, riskLevel: 'low', transactions: 5400, volume: 67.8 },
    { id: '8', name: 'Bitfinex', country: 'British Virgin Islands', city: 'Road Town', lat: 18.43, lng: -64.62, riskLevel: 'medium', transactions: 4900, volume: 112.5 },
  ];

  const latLngToCanvas = (lat: number, lng: number) => {
    const width = 1200;
    const height = 600;
    const x = ((lng + 180) / 360) * width;
    const y = ((90 - lat) / 180) * height;
    return { x: x * zoom + pan.x, y: y * zoom + pan.y };
  };

  const canvasToLatLng = (x: number, y: number) => {
    const width = 1200;
    const height = 600;
    const lng = ((x - pan.x) / zoom / width) * 360 - 180;
    const lat = 90 - ((y - pan.y) / zoom / height) * 180;
    return { lat, lng };
  };

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const width = canvas.width;
    const height = canvas.height;

    // Clear and set background
    const bgGradient = ctx.createLinearGradient(0, 0, 0, height);
    bgGradient.addColorStop(0, '#0a0d10');
    bgGradient.addColorStop(1, '#0f1317');
    ctx.fillStyle = bgGradient;
    ctx.fillRect(0, 0, width, height);

    // Draw grid
    ctx.strokeStyle = 'rgba(45, 56, 68, 0.3)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let lng = -180; lng <= 180; lng += 20) {
      const start = latLngToCanvas(90, lng);
      const end = latLngToCanvas(-90, lng);
      ctx.moveTo(start.x, start.y);
      ctx.lineTo(end.x, end.y);
    }
    for (let lat = -90; lat <= 90; lat += 20) {
      const start = latLngToCanvas(lat, -180);
      const end = latLngToCanvas(lat, 180);
      ctx.moveTo(start.x, start.y);
      ctx.lineTo(end.x, end.y);
    }
    ctx.stroke();

    // Draw continents outline (simplified)
    ctx.strokeStyle = 'rgba(122, 135, 148, 0.2)';
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    // Draw some basic continent shapes
    const continents = [
      [{ lat: 70, lng: -10 }, { lat: 35, lng: -10 }, { lat: 35, lng: 40 }, { lat: 70, lng: 40 }], // Europe
      [{ lat: 35, lng: -125 }, { lat: 15, lng: -125 }, { lat: 15, lng: -55 }, { lat: 45, lng: -75 }, { lat: 65, lng: -100 }], // N America
      [{ lat: 35, lng: 70 }, { lat: -10, lng: 50 }, { lat: -35, lng: 110 }, { lat: -10, lng: 140 }, { lat: 50, lng: 140 }], // Asia
    ];

    continents.forEach(continent => {
      const start = latLngToCanvas(continent[0].lat, continent[0].lng);
      ctx.moveTo(start.x, start.y);
      continent.forEach(point => {
        const pos = latLngToCanvas(point.lat, point.lng);
        ctx.lineTo(pos.x, pos.y);
      });
      ctx.closePath();
    });
    ctx.stroke();

    // Draw heatmap
    if (showHeatmap) {
      vasps.forEach(vasp => {
        const pos = latLngToCanvas(vasp.lat, vasp.lng);
        const radius = Math.sqrt(vasp.transactions / 50) * zoom;

        const gradient = ctx.createRadialGradient(pos.x, pos.y, 0, pos.x, pos.y, radius);
        gradient.addColorStop(0, 'rgba(245, 165, 36, 0.4)');
        gradient.addColorStop(0.5, 'rgba(245, 165, 36, 0.2)');
        gradient.addColorStop(1, 'rgba(245, 165, 36, 0)');

        ctx.fillStyle = gradient;
        ctx.beginPath();
        ctx.arc(pos.x, pos.y, radius, 0, Math.PI * 2);
        ctx.fill();
      });
    }

    // Draw VASP markers
    vasps.forEach(vasp => {
      const pos = latLngToCanvas(vasp.lat, vasp.lng);
      const radius = 10;
      const isSelected = selectedVASP?.id === vasp.id;
      const isHovered = hoveredVASP?.id === vasp.id;

      // Marker color based on risk
      let color = '#57c78a';
      if (vasp.riskLevel === 'medium') color = '#f5a524';
      if (vasp.riskLevel === 'high' || vasp.riskLevel === 'critical') color = '#ef4c4c';

      // Draw glow for selected/hovered
      if (isSelected || isHovered) {
        const glowGradient = ctx.createRadialGradient(pos.x, pos.y, radius, pos.x, pos.y, radius + 15);
        glowGradient.addColorStop(0, color + '60');
        glowGradient.addColorStop(1, color + '00');
        ctx.fillStyle = glowGradient;
        ctx.beginPath();
        ctx.arc(pos.x, pos.y, radius + 15, 0, Math.PI * 2);
        ctx.fill();
      }

      // Draw marker with gradient
      const markerGradient = ctx.createRadialGradient(pos.x - 3, pos.y - 3, 0, pos.x, pos.y, radius);
      markerGradient.addColorStop(0, color);
      markerGradient.addColorStop(1, color + 'cc');

      ctx.fillStyle = markerGradient;
      ctx.beginPath();
      ctx.arc(pos.x, pos.y, radius, 0, Math.PI * 2);
      ctx.fill();

      // Draw border
      ctx.strokeStyle = isSelected ? '#fff' : 'rgba(15, 19, 23, 0.8)';
      ctx.lineWidth = isSelected ? 3 : 2;
      ctx.stroke();

      // Draw pulse animation for selected
      if (isSelected) {
        ctx.strokeStyle = color + '80';
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(pos.x, pos.y, radius + 8, 0, Math.PI * 2);
        ctx.stroke();
      }

      // Draw label for hovered or selected
      if (isSelected || isHovered) {
        ctx.fillStyle = 'rgba(15, 19, 23, 0.95)';
        ctx.strokeStyle = 'rgba(245, 165, 36, 0.5)';
        ctx.lineWidth = 1;
        const labelWidth = 120;
        const labelHeight = 40;
        ctx.fillRect(pos.x - labelWidth / 2, pos.y - radius - labelHeight - 10, labelWidth, labelHeight);
        ctx.strokeRect(pos.x - labelWidth / 2, pos.y - radius - labelHeight - 10, labelWidth, labelHeight);

        ctx.fillStyle = '#e6ebf1';
        ctx.font = '600 12px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText(vasp.name, pos.x, pos.y - radius - 32);

        ctx.fillStyle = '#7a8794';
        ctx.font = '12px sans-serif';
        ctx.fillText(vasp.city, pos.x, pos.y - radius - 18);
      }
    });
  }, [vasps, zoom, pan, selectedVASP, showHeatmap, hoveredVASP]);

  const handleMouseDown = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const rect = canvas.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;

    const clickedVASP = vasps.find(vasp => {
      const pos = latLngToCanvas(vasp.lat, vasp.lng);
      const dx = x - pos.x;
      const dy = y - pos.y;
      return Math.sqrt(dx * dx + dy * dy) <= 10;
    });

    if (clickedVASP) {
      setSelectedVASP(clickedVASP);
    } else {
      setIsDragging(true);
      setDragStart({ x: e.clientX - pan.x, y: e.clientY - pan.y });
    }
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const rect = canvas.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;

    if (isDragging) {
      setPan({
        x: e.clientX - dragStart.x,
        y: e.clientY - dragStart.y,
      });
    } else {
      const hovered = vasps.find(vasp => {
        const pos = latLngToCanvas(vasp.lat, vasp.lng);
        const dx = x - pos.x;
        const dy = y - pos.y;
        return Math.sqrt(dx * dx + dy * dy) <= 10;
      });
      setHoveredVASP(hovered || null);
    }
  };

  const handleMouseUp = () => {
    setIsDragging(false);
  };

  const handleWheel = (e: React.WheelEvent<HTMLCanvasElement>) => {
    e.preventDefault();
    const delta = e.deltaY > 0 ? 0.9 : 1.1;
    setZoom(prev => Math.max(1, Math.min(4, prev * delta)));
  };

  const stats = {
    total: vasps.length,
    highRisk: vasps.filter(v => v.riskLevel === 'high' || v.riskLevel === 'critical').length,
    totalTxns: vasps.reduce((acc, v) => acc + v.transactions, 0),
    totalVolume: vasps.reduce((acc, v) => acc + v.volume, 0),
  };

  return (
    <main className="workspace" style={{ gridColumn: '2', gridRow: '2', display: 'flex' }}>
      {/* Left Sidebar */}
      <div style={{
        width: '320px',
        borderRight: '1px solid var(--line)',
        background: 'var(--bg-1)',
        display: 'flex',
        flexDirection: 'column',
      }}>
        <div style={{ padding: '24px 20px', borderBottom: '1px solid var(--line)' }}>
          <h3 style={{ fontSize: '15px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '16px' }}>
            Geographic Intelligence
          </h3>

          {/* Stats */}
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px', marginBottom: '20px' }}>
            <div style={{ padding: '12px', background: 'var(--bg-2)', borderRadius: '8px', border: '1px solid var(--line)' }}>
              <div style={{ fontSize: '10px', color: 'var(--ink-3)', marginBottom: '4px', fontWeight: '600', letterSpacing: '0.05em' }}>
                LOCATIONS
              </div>
              <div style={{ fontSize: '20px', fontWeight: '700', color: 'var(--accent)' }}>
                {stats.total}
              </div>
            </div>
            <div style={{ padding: '12px', background: 'var(--bg-2)', borderRadius: '8px', border: '1px solid var(--line)' }}>
              <div style={{ fontSize: '10px', color: 'var(--ink-3)', marginBottom: '4px', fontWeight: '600', letterSpacing: '0.05em' }}>
                HIGH RISK
              </div>
              <div style={{ fontSize: '20px', fontWeight: '700', color: 'var(--crit)' }}>
                {stats.highRisk}
              </div>
            </div>
          </div>

          {/* Controls */}
          <div style={{ marginBottom: '16px' }}>
            <label style={{ display: 'block', fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '10px', letterSpacing: '0.05em' }}>
              ZOOM
            </label>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <button
                className="icon-button"
                onClick={() => setZoom(prev => Math.max(1, prev - 0.2))}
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
                onClick={() => setZoom(prev => Math.min(4, prev + 0.2))}
                style={{ width: '36px', height: '36px' }}
              >
                <ZoomIn size={16} />
              </button>
            </div>
          </div>

          <div style={{ marginBottom: '16px' }}>
            <button
              onClick={() => setShowHeatmap(!showHeatmap)}
              style={{
                width: '100%',
                padding: '10px 12px',
                background: showHeatmap ? 'var(--bg-3)' : 'var(--bg-2)',
                border: `1px solid ${showHeatmap ? 'var(--accent)' : 'var(--line-strong)'}`,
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
              {showHeatmap ? <Eye size={14} /> : <EyeOff size={14} />}
              {showHeatmap ? 'Hide' : 'Show'} Heatmap
            </button>
          </div>

          <button
            onClick={() => {
              setZoom(1.8);
              setPan({ x: 400, y: 250 });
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

        {/* Selected VASP Details */}
        <div style={{ flex: 1, overflow: 'auto', padding: '20px' }} className="custom-scrollbar">
          {selectedVASP ? (
            <div>
              <label style={{ display: 'block', fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '12px', letterSpacing: '0.05em' }}>
                SELECTED LOCATION
              </label>
              <div style={{
                padding: '16px',
                background: 'var(--bg-2)',
                border: '1px solid var(--line-strong)',
                borderRadius: '8px',
                marginBottom: '16px',
              }}>
                <h4 style={{ fontSize: '15px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '8px' }}>
                  {selectedVASP.name}
                </h4>
                <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '12px' }}>
                  <MapPin size={12} color="var(--ink-3)" />
                  <span style={{ fontSize: '12px', color: 'var(--ink-2)' }}>
                    {selectedVASP.city}, {selectedVASP.country}
                  </span>
                </div>
                <div style={{
                  display: 'inline-block',
                  padding: '4px 10px',
                  borderRadius: '6px',
                  fontSize: '11px',
                  fontWeight: '600',
                  textTransform: 'uppercase',
                  letterSpacing: '0.05em',
                  background: selectedVASP.riskLevel === 'high' || selectedVASP.riskLevel === 'critical' ? 'rgba(239, 76, 76, 0.2)' : selectedVASP.riskLevel === 'medium' ? 'rgba(245, 165, 36, 0.2)' : 'rgba(87, 199, 138, 0.2)',
                  color: selectedVASP.riskLevel === 'high' || selectedVASP.riskLevel === 'critical' ? 'var(--crit)' : selectedVASP.riskLevel === 'medium' ? 'var(--warn)' : 'var(--good)',
                }}>
                  {selectedVASP.riskLevel} risk
                </div>

                <div style={{ marginTop: '16px', paddingTop: '16px', borderTop: '1px solid var(--line)', display: 'flex', flexDirection: 'column', gap: '10px' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12px' }}>
                    <span style={{ color: 'var(--ink-3)' }}>Transactions:</span>
                    <span className="mono" style={{ color: 'var(--ink-0)', fontWeight: '600' }}>
                      {selectedVASP.transactions.toLocaleString()}
                    </span>
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12px' }}>
                    <span style={{ color: 'var(--ink-3)' }}>Volume:</span>
                    <span className="mono" style={{ color: 'var(--ink-0)', fontWeight: '600' }}>
                      ${selectedVASP.volume.toFixed(1)}M
                    </span>
                  </div>
                </div>
              </div>
            </div>
          ) : (
            <div style={{ textAlign: 'center', color: 'var(--ink-3)', padding: '20px 0' }}>
              <Globe size={32} style={{ marginBottom: '12px', opacity: 0.5 }} />
              <div style={{ fontSize: '13px' }}>
                Click on a marker to view location details
              </div>
            </div>
          )}

          {/* All Locations List */}
          <div>
            <label style={{ display: 'block', fontSize: '11px', fontWeight: '600', color: 'var(--ink-3)', marginBottom: '12px', letterSpacing: '0.05em' }}>
              ALL LOCATIONS ({vasps.length})
            </label>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              {vasps.map(vasp => (
                <button
                  key={vasp.id}
                  onClick={() => setSelectedVASP(vasp)}
                  style={{
                    padding: '12px',
                    background: selectedVASP?.id === vasp.id ? 'var(--bg-3)' : 'var(--bg-2)',
                    border: `1px solid ${selectedVASP?.id === vasp.id ? 'var(--accent)' : 'var(--line)'}`,
                    borderRadius: '6px',
                    textAlign: 'left',
                    cursor: 'pointer',
                    transition: 'all 0.15s',
                  }}
                  onMouseEnter={(e) => {
                    if (selectedVASP?.id !== vasp.id) {
                      e.currentTarget.style.borderColor = 'var(--line-strong)';
                    }
                  }}
                  onMouseLeave={(e) => {
                    if (selectedVASP?.id !== vasp.id) {
                      e.currentTarget.style.borderColor = 'var(--line)';
                    }
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '6px' }}>
                    <span style={{ fontSize: '13px', fontWeight: '600', color: 'var(--ink-0)' }}>
                      {vasp.name}
                    </span>
                    <div style={{
                      width: '8px',
                      height: '8px',
                      borderRadius: '50%',
                      background: vasp.riskLevel === 'high' || vasp.riskLevel === 'critical' ? 'var(--crit)' : vasp.riskLevel === 'medium' ? 'var(--warn)' : 'var(--good)',
                    }} />
                  </div>
                  <div style={{ fontSize: '11px', color: 'var(--ink-3)' }}>
                    {vasp.country}
                  </div>
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Map Canvas */}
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
      </div>
    </main>
  );
}
