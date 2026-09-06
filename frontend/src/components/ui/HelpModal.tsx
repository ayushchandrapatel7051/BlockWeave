'use client';

import { X, Keyboard, Book, FileText, ExternalLink } from 'lucide-react';

interface HelpModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export default function HelpModal({ isOpen, onClose }: HelpModalProps) {
  if (!isOpen) return null;

  const shortcuts = [
    { keys: ['Ctrl', 'K'], description: 'Open command palette' },
    { keys: ['Esc'], description: 'Close modal/dialog' },
    { keys: ['Ctrl', 'N'], description: 'Create new case' },
    { keys: ['Ctrl', 'S'], description: 'Save current view' },
    { keys: ['Ctrl', '/'], description: 'Show keyboard shortcuts' },
    { keys: ['Tab'], description: 'Navigate between panels' },
  ];

  return (
    <div
      className="fixed inset-0 z-50 bg-black bg-opacity-65 grid place-items-center"
      onClick={onClose}
    >
      <div
        className="panel border border-line-strong rounded-lg w-full max-w-2xl max-h-[80vh] overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="panel-header">
          <span className="panel-title">
            <Book size={14} color="var(--accent)" /> Help & Documentation
          </span>
          <button className="icon-button" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <div className="panel-body custom-scrollbar">
          <div className="p-6">
            <section className="mb-8">
              <h3 className="flex items-center gap-2 text-lg font-semibold mb-4 text-ink-0">
                <Keyboard size={18} color="var(--accent)" />
                Keyboard Shortcuts
              </h3>
              <div className="grid gap-3">
                {shortcuts.map((shortcut, i) => (
                  <div
                    key={i}
                    className="flex items-center justify-between p-3 bg-bg-2 rounded border border-line"
                  >
                    <span className="text-sm text-ink-1">{shortcut.description}</span>
                    <div className="flex gap-1">
                      {shortcut.keys.map((key, j) => (
                        <kbd key={j} className="kbd">
                          {key}
                        </kbd>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </section>

            <section className="mb-8">
              <h3 className="flex items-center gap-2 text-lg font-semibold mb-4 text-ink-0">
                <FileText size={18} color="var(--info)" />
                Quick Start Guide
              </h3>
              <div className="space-y-4 text-sm text-ink-2">
                <div className="p-4 bg-bg-2 rounded border border-line">
                  <h4 className="font-semibold text-ink-0 mb-2">1. Analyze a Wallet</h4>
                  <p>
                    Enter a wallet address in the search field and click "Find network" to start
                    an investigation. The system will trace transactions and attribute the wallet
                    to known VASPs.
                  </p>
                </div>
                <div className="p-4 bg-bg-2 rounded border border-line">
                  <h4 className="font-semibold text-ink-0 mb-2">2. View Network Graph</h4>
                  <p>
                    Explore the transaction network in the center panel. Click nodes to inspect
                    wallet details, hover to see connections, and use controls to adjust the view.
                  </p>
                </div>
                <div className="p-4 bg-bg-2 rounded border border-line">
                  <h4 className="font-semibold text-ink-0 mb-2">3. Monitor Live Activity</h4>
                  <p>
                    Track real-time events in the right panel. Critical alerts, new attributions,
                    and system updates appear automatically.
                  </p>
                </div>
                <div className="p-4 bg-bg-2 rounded border border-line">
                  <h4 className="font-semibold text-ink-0 mb-2">4. Manage Cases</h4>
                  <p>
                    Create investigations from the Cases page, assign risk levels, and track
                    progress. Export reports for compliance and documentation.
                  </p>
                </div>
              </div>
            </section>

            <section>
              <h3 className="text-lg font-semibold mb-4 text-ink-0">Resources</h3>
              <div className="grid gap-2">
                <a
                  href="#"
                  className="flex items-center justify-between p-3 bg-bg-2 rounded border border-line hover:border-accent transition-colors"
                >
                  <span className="text-sm text-ink-1">Full Documentation</span>
                  <ExternalLink size={14} color="var(--ink-3)" />
                </a>
                <a
                  href="#"
                  className="flex items-center justify-between p-3 bg-bg-2 rounded border border-line hover:border-accent transition-colors"
                >
                  <span className="text-sm text-ink-1">API Reference</span>
                  <ExternalLink size={14} color="var(--ink-3)" />
                </a>
                <a
                  href="#"
                  className="flex items-center justify-between p-3 bg-bg-2 rounded border border-line hover:border-accent transition-colors"
                >
                  <span className="text-sm text-ink-1">Video Tutorials</span>
                  <ExternalLink size={14} color="var(--ink-3)" />
                </a>
                <a
                  href="#"
                  className="flex items-center justify-between p-3 bg-bg-2 rounded border border-line hover:border-accent transition-colors"
                >
                  <span className="text-sm text-ink-1">Contact Support</span>
                  <ExternalLink size={14} color="var(--ink-3)" />
                </a>
              </div>
            </section>
          </div>
        </div>
      </div>
    </div>
  );
}
