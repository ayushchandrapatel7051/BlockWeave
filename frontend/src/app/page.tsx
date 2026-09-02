'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import LoadingScreen from '@/components/ui/LoadingScreen';
import apiClient from '@/lib/api';

export default function HomePage() {
  const router = useRouter();
  const [walletAddress, setWalletAddress] = useState('');
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [progress, setProgress] = useState(0);
  const [currentStage, setCurrentStage] = useState('');
  const [stages, setStages] = useState([
    { name: 'Validating address', status: 'pending' as const },
    { name: 'Fetching transaction history', status: 'pending' as const },
    { name: 'Tracing transaction paths', status: 'pending' as const },
    { name: 'Identifying VASPs', status: 'pending' as const },
    { name: 'Calculating confidence', status: 'pending' as const },
    { name: 'Assessing risk', status: 'pending' as const },
  ]);

  const handleAnalyze = async () => {
    if (!walletAddress.trim()) return;

    setIsAnalyzing(true);
    setProgress(0);

    try {
      // Simulate progress for demo (replace with real API call)
      const stageNames = [
        'Validating address',
        'Fetching transaction history',
        'Tracing transaction paths',
        'Identifying VASPs',
        'Calculating confidence',
        'Assessing risk',
      ];

      for (let i = 0; i < stageNames.length; i++) {
        setCurrentStage(stageNames[i]);
        setProgress(((i + 1) / stageNames.length) * 100);

        // Update stages
        setStages((prev) =>
          prev.map((stage, idx) => ({
            ...stage,
            status: idx < i ? 'complete' : idx === i ? 'active' : 'pending',
          }))
        );

        await new Promise((resolve) => setTimeout(resolve, 1500));
      }

      // Navigate to results
      router.push(`/analysis/${walletAddress.slice(0, 10)}`);
    } catch (error) {
      console.error('Analysis error:', error);
      setIsAnalyzing(false);
    }
  };

  return (
    <>
      {/* Loading Screen Overlay */}
      {isAnalyzing && (
        <LoadingScreen
          progress={progress}
          currentStage={currentStage}
          stages={stages}
        />
      )}

      <div className="min-h-screen relative overflow-hidden">
        {/* Background particles effect (placeholder) */}
        <div className="absolute inset-0 opacity-30">
          <div className="absolute inset-0 bg-gradient-to-br from-accent-primary/10 via-transparent to-accent-secondary/10" />
        </div>

        {/* Main content */}
        <div className="relative z-10">
        {/* Header */}
        <header className="border-b border-slate-800 backdrop-blur-sm bg-bg-secondary/50">
          <div className="container mx-auto px-6 py-4 flex items-center justify-between">
            <div className="flex items-center space-x-3">
              <div className="w-10 h-10 bg-accent-primary rounded-lg flex items-center justify-center">
                <span className="text-2xl">⬡</span>
              </div>
              <div>
                <h1 className="text-xl font-display font-bold text-accent-primary">
                  BLOCKCHAIN INTELLIGENCE
                </h1>
                <p className="text-xs text-text-secondary">SAHYOG Integration</p>
              </div>
            </div>

            <nav className="flex items-center space-x-6">
              <Link href="/" className="text-text-primary hover:text-accent-primary transition-colors">
                Dashboard
              </Link>
              <Link href="/cases" className="text-text-secondary hover:text-accent-primary transition-colors">
                Cases
              </Link>
              <Link href="/analytics" className="text-text-secondary hover:text-accent-primary transition-colors">
                Analytics
              </Link>
              <button className="px-4 py-2 bg-bg-tertiary rounded-lg text-text-primary hover:bg-bg-hover transition-colors">
                Login
              </button>
            </nav>
          </div>
        </header>

        {/* Hero section */}
        <div className="container mx-auto px-6 py-12">
          {/* Title */}
          <div className="text-center mb-12">
            <h2 className="text-4xl font-display font-bold mb-4 text-glow">
              BLOCKCHAIN INTELLIGENCE HUB
            </h2>
            <p className="text-text-secondary text-lg">
              Automated attribution of cryptocurrency wallets to VASPs
            </p>
          </div>

          {/* Stats Cards */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mb-12">
            <div className="glass-card p-6">
              <div className="text-text-secondary text-sm mb-2">ACTIVE CASES</div>
              <div className="text-4xl font-bold text-accent-primary mb-1">127</div>
              <div className="text-accent-success text-sm">▲ 12% increase</div>
            </div>

            <div className="glass-card p-6">
              <div className="text-text-secondary text-sm mb-2">RISK ALERTS</div>
              <div className="text-4xl font-bold text-accent-danger mb-1">🔴 23</div>
              <div className="text-text-secondary text-sm">CRITICAL</div>
            </div>

            <div className="glass-card p-6">
              <div className="text-text-secondary text-sm mb-2">ATTRIBUTION SUCCESS</div>
              <div className="text-4xl font-bold text-accent-success mb-1">87.3%</div>
              <div className="text-text-secondary text-sm">Last 30 days</div>
            </div>
          </div>

          {/* Wallet Analysis Section */}
          <div className="glass-card p-8 mb-12">
            <h3 className="text-2xl font-display font-bold mb-6 text-center">
              🔍 WALLET ANALYSIS COMMAND
            </h3>

            <div className="max-w-3xl mx-auto">
              <div className="mb-4">
                <input
                  type="text"
                  value={walletAddress}
                  onChange={(e) => setWalletAddress(e.target.value)}
                  placeholder="Enter wallet address or transaction hash..."
                  className="input-primary text-lg"
                  disabled={isAnalyzing}
                />
              </div>

              <div className="flex justify-center mb-6">
                <button
                  onClick={handleAnalyze}
                  disabled={!walletAddress.trim() || isAnalyzing}
                  className="btn-primary px-8 py-3 text-lg disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  {isAnalyzing ? (
                    <span className="flex items-center">
                      <span className="spinner mr-2"></span>
                      ANALYZING...
                    </span>
                  ) : (
                    'ANALYZE'
                  )}
                </button>
              </div>

              <div className="flex justify-center space-x-4 text-sm">
                <button className="text-accent-primary hover:text-accent-primary/80 transition-colors">
                  📋 Paste
                </button>
                <button className="text-accent-primary hover:text-accent-primary/80 transition-colors">
                  📷 Scan QR
                </button>
                <button className="text-accent-primary hover:text-accent-primary/80 transition-colors">
                  📁 Upload CSV
                </button>
              </div>
            </div>
          </div>

          {/* Two-column layout */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-12">
            {/* Recent Investigations */}
            <div className="glass-card p-6">
              <h3 className="text-xl font-bold mb-4 flex items-center">
                <span className="text-accent-primary mr-2">📊</span>
                RECENT INVESTIGATIONS
              </h3>

              <div className="space-y-3">
                {[
                  { id: '#2024-CR-089', wallet: '0x742d35...', vasp: 'Binance', risk: 73, status: 'completed' },
                  { id: '#2024-CR-088', wallet: '1A1zP1eP...', vasp: 'Coinbase', risk: 45, status: 'completed' },
                  { id: '#2024-CR-087', wallet: 'T9yD14N...', vasp: 'Kraken', risk: 87, status: 'in_progress' },
                ].map((item) => (
                  <div
                    key={item.id}
                    className="p-4 bg-bg-tertiary rounded-lg border border-slate-700 hover:border-accent-primary/50 transition-colors cursor-pointer"
                  >
                    <div className="flex justify-between items-start mb-2">
                      <span className="font-mono text-sm text-accent-primary">{item.id}</span>
                      <span className={`badge ${item.risk > 70 ? 'badge-danger' : item.risk > 50 ? 'badge-warning' : 'badge-success'}`}>
                        Risk: {item.risk}
                      </span>
                    </div>
                    <div className="font-mono text-xs text-text-secondary mb-1">
                      {item.wallet}
                    </div>
                    <div className="flex justify-between items-center text-sm">
                      <span className="text-accent-success">🏦 {item.vasp}</span>
                      <span className={`text-xs ${item.status === 'completed' ? 'text-accent-success' : 'text-accent-warning'}`}>
                        {item.status === 'completed' ? '✓ Complete' : '⧗ In Progress'}
                      </span>
                    </div>
                  </div>
                ))}
              </div>

              <button className="w-full mt-4 py-2 text-accent-primary hover:bg-bg-tertiary rounded-lg transition-colors">
                View All →
              </button>
            </div>

            {/* Live Activity Stream */}
            <div className="glass-card p-6">
              <h3 className="text-xl font-bold mb-4 flex items-center">
                <span className="text-accent-primary mr-2">🔴</span>
                LIVE ACTIVITY STREAM
              </h3>

              <div className="space-y-2 custom-scrollbar overflow-y-auto max-h-80">
                {[
                  { type: 'success', message: 'Analysis completed: 0x7a3f... → Binance (94% confidence)' },
                  { type: 'warning', message: 'High-risk wallet detected: 1A1zP... (Risk: 87)' },
                  { type: 'success', message: 'VASP attributed: 3Jx9... → Kraken Exchange' },
                  { type: 'danger', message: 'Sanctioned address match: bc1q... (OFAC List)' },
                  { type: 'info', message: 'New case created: #2024-CR-090' },
                  { type: 'success', message: 'Report generated for case #2024-CR-089' },
                ].map((activity, idx) => (
                  <div
                    key={idx}
                    className="p-3 bg-bg-tertiary rounded-lg border border-slate-700 text-sm flex items-start space-x-3"
                  >
                    <span className="text-lg">
                      {activity.type === 'success' && '🟢'}
                      {activity.type === 'warning' && '🟡'}
                      {activity.type === 'danger' && '🔴'}
                      {activity.type === 'info' && '🔵'}
                    </span>
                    <span className="text-text-secondary flex-1">{activity.message}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Footer */}
          <div className="text-center text-text-tertiary text-sm">
            <p>
              Smart India Hackathon 2026 | Ministry of Home Affairs (I4C)
            </p>
            <p className="mt-2">
              Built with ❤️ for law enforcement investigations
            </p>
          </div>
        </div>
      </div>
      </div>
    </>
  );
}
