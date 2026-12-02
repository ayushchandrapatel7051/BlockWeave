import { useEffect, type ReactNode, type RefObject } from 'react';
import { RotateCcw, ZoomIn, ZoomOut } from 'lucide-react';

export function useExplorerWheel(
  canvasRef: RefObject<HTMLCanvasElement>,
  zoom: number,
  onZoom: (value: number) => void
) {
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const handleWheel = (event: WheelEvent) => {
      if (!event.ctrlKey && !event.metaKey) return;
      event.preventDefault();
      onZoom(zoom * (event.deltaY > 0 ? 0.9 : 1.1));
    };

    canvas.addEventListener('wheel', handleWheel, { passive: false });
    return () => canvas.removeEventListener('wheel', handleWheel);
  }, [canvasRef, zoom, onZoom]);
}

export function ExplorerControls({
  zoom,
  step,
  onZoom,
  onReset,
  children,
}: {
  zoom: number;
  step: number;
  onZoom: (value: number) => void;
  onReset: () => void;
  children?: ReactNode;
}) {
  return (
    <div className="explorer-controls">
      {children}
      <div className="explorer-zoom" role="group" aria-label="Zoom controls">
        <button className="icon-button" aria-label="Zoom out" onClick={() => onZoom(zoom - step)}>
          <ZoomOut size={15} />
        </button>
        <output className="mono" aria-label="Zoom level">
          {Math.round(zoom * 100)}%
        </output>
        <button className="icon-button" aria-label="Zoom in" onClick={() => onZoom(zoom + step)}>
          <ZoomIn size={15} />
        </button>
      </div>
      <button className="icon-button" aria-label="Reset view" title="Reset view" onClick={onReset}>
        <RotateCcw size={14} />
      </button>
    </div>
  );
}
