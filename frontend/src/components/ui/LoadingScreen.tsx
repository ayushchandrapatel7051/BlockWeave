'use client';

interface LoadingScreenProps {
  progress: number;
  currentStage: string;
  stages: Array<{ name: string; status: 'complete' | 'active' | 'pending' }>;
}

export default function LoadingScreen({ progress, currentStage, stages }: LoadingScreenProps) {
  return (
    <div className="fixed inset-0 bg-bg-primary/95 backdrop-blur-sm z-50 flex items-center justify-center">
      <div className="max-w-2xl w-full px-8">
        {/* Title */}
        <div className="text-center mb-8">
          <h2 className="text-3xl font-display font-bold text-glow mb-2">
            ⬡ ANALYZING BLOCKCHAIN ⬡
          </h2>
          <p className="text-text-secondary">
            Tracing transactions and identifying VASPs...
          </p>
        </div>

        {/* Progress Bar */}
        <div className="mb-8">
          <div className="relative h-3 bg-bg-tertiary rounded-full overflow-hidden">
            <div
              className="absolute inset-y-0 left-0 bg-gradient-to-r from-accent-primary via-accent-secondary to-accent-primary bg-[length:200%_100%] transition-all duration-500 animate-gradient-shift"
              style={{ width: `${progress}%` }}
            ></div>
          </div>
          <div className="flex justify-between mt-2">
            <span className="text-sm text-text-secondary">Progress</span>
            <span className="text-sm font-bold text-accent-primary">{progress}%</span>
          </div>
        </div>

        {/* Current Stage */}
        <div className="text-center mb-6">
          <div className="text-lg font-semibold text-accent-primary mb-1">
            {currentStage}
          </div>
        </div>

        {/* Stages Checklist */}
        <div className="glass-card p-6 mb-6">
          <div className="space-y-3">
            {stages.map((stage, idx) => (
              <div key={idx} className="flex items-center gap-3">
                <div className="flex-shrink-0">
                  {stage.status === 'complete' ? (
                    <div className="w-6 h-6 rounded-full bg-accent-success flex items-center justify-center">
                      <span className="text-white text-sm">✓</span>
                    </div>
                  ) : stage.status === 'active' ? (
                    <div className="w-6 h-6 rounded-full border-2 border-accent-primary flex items-center justify-center">
                      <div className="w-3 h-3 rounded-full bg-accent-primary animate-pulse"></div>
                    </div>
                  ) : (
                    <div className="w-6 h-6 rounded-full border-2 border-slate-600"></div>
                  )}
                </div>
                <span
                  className={`text-sm ${
                    stage.status === 'complete'
                      ? 'text-accent-success'
                      : stage.status === 'active'
                      ? 'text-accent-primary'
                      : 'text-text-tertiary'
                  }`}
                >
                  {stage.name}
                </span>
              </div>
            ))}
          </div>
        </div>

        {/* Animated Graphic */}
        <div className="flex justify-center">
          <div className="relative w-32 h-32">
            {/* Rotating hexagon */}
            <svg
              className="absolute inset-0 animate-spin"
              style={{ animationDuration: '3s' }}
              viewBox="0 0 100 100"
            >
              <polygon
                points="50,5 95,27.5 95,72.5 50,95 5,72.5 5,27.5"
                fill="none"
                stroke="url(#gradient)"
                strokeWidth="2"
                strokeDasharray="300"
                strokeDashoffset="0"
              >
                <animate
                  attributeName="stroke-dashoffset"
                  from="0"
                  to="600"
                  dur="2s"
                  repeatCount="indefinite"
                />
              </polygon>
              <defs>
                <linearGradient id="gradient" x1="0%" y1="0%" x2="100%" y2="100%">
                  <stop offset="0%" stopColor="#00d9ff" />
                  <stop offset="50%" stopColor="#7c3aed" />
                  <stop offset="100%" stopColor="#00d9ff" />
                </linearGradient>
              </defs>
            </svg>
          </div>
        </div>

        {/* Stats */}
        <div className="grid grid-cols-3 gap-4 mt-6 text-center text-sm">
          <div>
            <div className="text-text-secondary">Processed</div>
            <div className="font-bold text-accent-primary">247 TXs</div>
          </div>
          <div>
            <div className="text-text-secondary">Analyzed</div>
            <div className="font-bold text-accent-primary">1,823 Edges</div>
          </div>
          <div>
            <div className="text-text-secondary">Time</div>
            <div className="font-bold text-accent-primary">~15s</div>
          </div>
        </div>
      </div>
    </div>
  );
}
