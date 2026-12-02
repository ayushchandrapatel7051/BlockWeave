'use client';

import { useRef, useState, useEffect } from 'react';
import { Clock3, ZoomIn, ZoomOut, Play, Pause, SkipBack, SkipForward, Maximize2, ArrowLeft } from 'lucide-react';
import Link from 'next/link';
import { WorkspaceHeader } from '@/components/layout/WorkspaceHeader';

type Transaction = {
  id: string;
  timestamp: Date;
  from: string;
  to: string;
  amount: number;
  currency: string;
  risk: number;
  chain: string;
  type: 'transfer' | 'deposit' | 'withdrawal';
};

export default function TransactionTimeline() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [transactions, setTransactions] = useState<Transaction[]>([]);
  const [zoom, setZoom] = useState(1);
  const [scrollPosition, setScrollPosition] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [playbackSpeed, setPlaybackSpeed] = useState(1);
  const [selectedTx, setSelectedTx] = useState<Transaction | null>(null);
  const [hoveredTx, setHoveredTx] = useState<Transaction | null>(null);
  const [timeRange, setTimeRange] = useState<{ start: Date; end: Date } | null>(null);

  // Generate sample transactions
  useEffect(() => {
    const now = new Date();
    const txs: Transaction[] = [];

    for (let i = 0; i < 100; i++) {
      const timestamp = new Date(now.getTime() - Math.random() * 7 * 24 * 60 * 60 * 1000);
      txs.push({
        id: `tx-${i}`,
        timestamp,
        from: `0x${Math.random().toString(16).slice(2, 10)}...${Math.random().toString(16).slice(2, 6)}`,
        to: `0x${Math.random().toString(16).slice(2, 10)}...${Math.random().toString(16).slice(2, 6)}`,
        amount: Math.random() * 10,
        currency: ['ETH', 'BTC', 'USDT'][Math.floor(Math.random() * 3)],
        risk: Math.floor(Math.random() * 100),
        chain: ['ETH', 'BTC', 'TRX'][Math.floor(Math.random() * 3)],
        type: ['transfer', 'deposit', 'withdrawal'][Math.floor(Math.random() * 3)] as any,
      });
    }

    txs.sort((a, b) => a.timestamp.getTime() - b.timestamp.getTime());
    setTransactions(txs);

    if (txs.length > 0) {
      setTimeRange({
        start: txs[0].timestamp,
        end: txs[txs.length - 1].timestamp,
      });
    }
  }, []);

  // Draw timeline
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !timeRange) return;

    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const width = canvas.width;
    const height = canvas.height;

    // Clear
    ctx.fillStyle = '#0a0d10';
    ctx.fillRect(0, 0, width, height);

    const timelineHeight = height - 100;
    const startTime = timeRange.start.getTime();
    const endTime = timeRange.end.getTime();
    const timeRange_ms = endTime - startTime;

    // Draw grid lines
    ctx.strokeStyle = 'rgba(45, 56, 68, 0.3)';
    ctx.lineWidth = 1;

    const gridInterval = timeRange_ms / 10;
    for (let i = 0; i <= 10; i++) {
      const x = (i / 10) * width * zoom - scrollPosition;
      if (x >= 0 && x <= width) {
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, timelineHeight);
        ctx.stroke();

        // Time labels
        const time = new Date(startTime + i * gridInterval);
        ctx.fillStyle = '#7a8794';
        ctx.font = '10px monospace';
        ctx.fillText(
          time.toLocaleDateString('en-US', { month: 'short', day: 'numeric' }),
          x + 5,
          timelineHeight + 20
        );
      }
    }

    // Draw risk level bands
    const riskBands = [
      { level: 'Low', y: timelineHeight * 0.75, height: timelineHeight * 0.25, color: 'rgba(87, 199, 138, 0.1)' },
      { level: 'Medium', y: timelineHeight * 0.5, height: timelineHeight * 0.25, color: 'rgba(245, 165, 36, 0.1)' },
      { level: 'High', y: timelineHeight * 0.25, height: timelineHeight * 0.25, color: 'rgba(239, 76, 76, 0.1)' },
      { level: 'Critical', y: 0, height: timelineHeight * 0.25, color: 'rgba(239, 76, 76, 0.2)' },
    ];

    riskBands.forEach(band => {
      ctx.fillStyle = band.color;
      ctx.fillRect(0, band.y, width, band.height);

      ctx.fillStyle = '#4e5966';
      ctx.font = '11px sans-serif';
      ctx.fillText(band.level, 10, band.y + 20);
    });

    // Draw transactions
    transactions.forEach(tx => {
      const timeSinceStart = tx.timestamp.getTime() - startTime;
      const x = (timeSinceStart / timeRange_ms) * width * zoom - scrollPosition;

      if (x < -20 || x > width + 20) return;

      const y = timelineHeight * (1 - tx.risk / 100);

      // Dot color based on risk
      let color = '#57c78a';
      if (tx.risk >= 80) color = '#ef4c4c';
      else if (tx.risk >= 60) color = '#f5a524';

      // Draw connection line if hovered or selected
      if (selectedTx?.id === tx.id || hoveredTx?.id === tx.id) {
        ctx.strokeStyle = color + '40';
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(x, timelineHeight);
        ctx.lineTo(x, y);
        ctx.stroke();
      }

      // Draw dot
      const radius = selectedTx?.id === tx.id ? 8 : hoveredTx?.id === tx.id ? 6 : 4;

      // Glow effect for selected
      if (selectedTx?.id === tx.id) {
        const gradient = ctx.createRadialGradient(x, y, 0, x, y, radius + 8);
        gradient.addColorStop(0, color + '60');
        gradient.addColorStop(1, color + '00');
        ctx.fillStyle = gradient;
        ctx.beginPath();
        ctx.arc(x, y, radius + 8, 0, Math.PI * 2);
        ctx.fill();
      }

      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(x, y, radius, 0, Math.PI * 2);
      ctx.fill();

      ctx.strokeStyle = selectedTx?.id === tx.id ? '#fff' : 'rgba(10, 13, 16, 0.8)';
      ctx.lineWidth = 2;
      ctx.stroke();

      // Amount label for selected/hovered
      if (selectedTx?.id === tx.id || hoveredTx?.id === tx.id) {
        ctx.fillStyle = 'rgba(15, 19, 23, 0.95)';
        ctx.fillRect(x - 40, y - 40, 80, 30);
        ctx.strokeStyle = color;
        ctx.strokeRect(x - 40, y - 40, 80, 30);

        ctx.fillStyle = '#e6ebf1';
        ctx.font = '110px monospace';
        ctx.textAlign = 'center';
        ctx.fillText(`${tx.amount.toFixed(2)} ${tx.currency}`, x, y - 28);
        ctx.fillStyle = color;
        ctx.font = 'bold 10px sans-serif';
        ctx.fillText(`Risk: ${tx.risk}`, x, y - 16);
      }
    });

    // Draw playback indicator
    if (isPlaying) {
      const x = ((Date.now() - startTime) / timeRange_ms) * width * zoom - scrollPosition;
      ctx.strokeStyle = '#f5a524';
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, timelineHeight);
      ctx.stroke();
    }

  }, [transactions, zoom, scrollPosition, selectedTx, hoveredTx, timeRange, isPlaying]);

  const handleMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas || !timeRange) return;

    const rect = canvas.getBoundingClientRect();
    const x = (e.clientX - rect.left) * canvas.width / rect.width;
    const y = (e.clientY - rect.top) * canvas.height / rect.height;

    const width = canvas.width;
    const timelineHeight = canvas.height - 100;
    const startTime = timeRange.start.getTime();
    const endTime = timeRange.end.getTime();
    const timeRange_ms = endTime - startTime;

    let found: Transaction | null = null;
    let minDist = Infinity;

    transactions.forEach(tx => {
      const timeSinceStart = tx.timestamp.getTime() - startTime;
      const txX = (timeSinceStart / timeRange_ms) * width * zoom - scrollPosition;
      const txY = timelineHeight * (1 - tx.risk / 100);

      const dist = Math.sqrt(Math.pow(x - txX, 2) + Math.pow(y - txY, 2));
      if (dist < 10 && dist < minDist) {
        found = tx;
        minDist = dist;
      }
    });

    setHoveredTx(found);
  };

  const handleClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (hoveredTx) {
      setSelectedTx(hoveredTx);
    }
  };

  const handleWheel = (e: React.WheelEvent<HTMLCanvasElement>) => {
    e.preventDefault();
    if (e.ctrlKey || e.metaKey) {
      // Zoom
      const delta = e.deltaY > 0 ? 0.9 : 1.1;
      setZoom(prev => Math.max(1, Math.min(10, prev * delta)));
    } else {
      // Scroll
      setScrollPosition(prev => Math.max(0, prev + e.deltaY));
    }
  };

  return (
    <main className="workspace-page custom-scrollbar">
      <div className="workspace-content">
        <WorkspaceHeader
          icon={Clock3}
          title="Transaction Timeline"
          description="Explore the timing and risk of sample transactions."
          actions={<Link href="/visualizations" className="btn-secondary"><ArrowLeft size={14} /> Visualizations</Link>}
        />

        {/* Controls */}
        <div style={{ display: 'flex', gap: '16px', marginBottom: '24px' }}>
          <div className="workspace-toolbar flex-1 justify-center">
            <button
              className="icon-button"
              aria-label={isPlaying ? 'Pause timeline' : 'Play timeline'}
              onClick={() => setIsPlaying(!isPlaying)}
              style={{ width: '40px', height: '40px' }}
            >
              {isPlaying ? <Pause size={20} /> : <Play size={20} />}
            </button>

            <button
              className="icon-button"
              aria-label="Start of timeline"
              onClick={() => setScrollPosition(0)}
              style={{ width: '36px', height: '36px' }}
            >
              <SkipBack size={16} />
            </button>

            <button
              className="icon-button"
              aria-label="Scroll backward"
              onClick={() => setScrollPosition(prev => Math.max(0, prev - 100))}
              style={{ width: '36px', height: '36px' }}
            >
              <ZoomOut size={16} />
            </button>

            <div style={{ flex: 1, height: '4px', background: 'var(--bg-3)', borderRadius: '2px', position: 'relative' }}>
              <div style={{
                width: `${Math.min(100, (scrollPosition / (zoom * 1200)) * 100)}%`,
                height: '100%',
                background: 'var(--accent)',
                borderRadius: '2px',
              }} />
            </div>

            <button
              className="icon-button"
              aria-label="Scroll forward"
              onClick={() => setScrollPosition(prev => prev + 100)}
              style={{ width: '36px', height: '36px' }}
            >
              <ZoomIn size={16} />
            </button>

            <button
              className="icon-button"
              aria-label="End of timeline"
              onClick={() => setScrollPosition(zoom * 1200)}
              style={{ width: '36px', height: '36px' }}
            >
              <SkipForward size={16} />
            </button>

            <button
              className="icon-button"
              aria-label="Reset timeline"
              onClick={() => { setZoom(1); setScrollPosition(0); }}
              style={{ width: '36px', height: '36px' }}
            >
              <Maximize2 size={16} />
            </button>

            <div style={{ paddingLeft: '16px', borderLeft: '1px solid var(--line)', fontSize: '13px', color: 'var(--ink-2)', fontFamily: 'var(--font-jetbrains-mono)' }}>
              Zoom: {zoom.toFixed(1)}x
            </div>
          </div>
        </div>

        {/* Timeline Canvas */}
        <div className="panel" style={{ padding: '24px', border: '1px solid var(--line)', marginBottom: '24px' }}>
          <div className="workspace-table-scroll">
            <canvas
              ref={canvasRef}
              width={1500}
              height={600}
              className="visualization-data-canvas"
              style={{ width: '100%', cursor: 'crosshair', display: 'block' }}
              onMouseMove={handleMouseMove}
              onClick={handleClick}
              onWheel={handleWheel}
            />
          </div>
        </div>

        {/* Selected Transaction Details */}
        {selectedTx && (
          <div className="panel p-4 sm:p-5">
            <h3 style={{ fontSize: '15px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '16px' }}>
              Transaction Details
            </h3>
            <div className="workspace-grid mb-4">
              <div>
                <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginBottom: '4px', fontWeight: '600', letterSpacing: '0.05em' }}>
                  TIMESTAMP
                </div>
                <div style={{ fontSize: '13px', color: 'var(--ink-0)', fontFamily: 'var(--font-jetbrains-mono)' }}>
                  {selectedTx.timestamp.toLocaleString()}
                </div>
              </div>
              <div>
                <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginBottom: '4px', fontWeight: '600', letterSpacing: '0.05em' }}>
                  AMOUNT
                </div>
                <div style={{ fontSize: '13px', color: 'var(--ink-0)', fontFamily: 'var(--font-jetbrains-mono)' }}>
                  {selectedTx.amount.toFixed(4)} {selectedTx.currency}
                </div>
              </div>
              <div>
                <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginBottom: '4px', fontWeight: '600', letterSpacing: '0.05em' }}>
                  FROM
                </div>
                <div style={{ fontSize: '13px', color: 'var(--ink-1)', fontFamily: 'var(--font-jetbrains-mono)' }}>
                  {selectedTx.from}
                </div>
              </div>
              <div>
                <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginBottom: '4px', fontWeight: '600', letterSpacing: '0.05em' }}>
                  TO
                </div>
                <div style={{ fontSize: '13px', color: 'var(--ink-1)', fontFamily: 'var(--font-jetbrains-mono)' }}>
                  {selectedTx.to}
                </div>
              </div>
              <div>
                <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginBottom: '4px', fontWeight: '600', letterSpacing: '0.05em' }}>
                  RISK SCORE
                </div>
                <div style={{
                  fontSize: '18px',
                  fontWeight: '700',
                  color: selectedTx.risk >= 80 ? 'var(--crit)' : selectedTx.risk >= 60 ? 'var(--warn)' : 'var(--good)',
                }}>
                  {selectedTx.risk}/100
                </div>
              </div>
              <div>
                <div style={{ fontSize: '11px', color: 'var(--ink-3)', marginBottom: '4px', fontWeight: '600', letterSpacing: '0.05em' }}>
                  CHAIN
                </div>
                <span className="chain">{selectedTx.chain}</span>
              </div>
            </div>
          </div>
        )}
      </div>
    </main>
  );
}
