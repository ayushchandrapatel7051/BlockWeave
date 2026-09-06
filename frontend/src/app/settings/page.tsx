'use client';

import { Settings, Save, Database, Key, Bell, User } from 'lucide-react';
import { useState } from 'react';

export default function SettingsPage() {
  const [apiEndpoint, setApiEndpoint] = useState('http://localhost:8000');
  const [notificationsEnabled, setNotificationsEnabled] = useState(true);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [refreshInterval, setRefreshInterval] = useState(5);

  const handleSave = () => {
    // TODO: Save settings
    alert('Settings saved successfully');
  };

  return (
    <main className="workspace" style={{ gridColumn: '2', gridRow: '2', display: 'block', overflow: 'auto' }}>
      <div className="h-full overflow-auto custom-scrollbar bg-bg-0 p-6">
      <h1 className="text-2xl font-bold text-ink-0 mb-6 flex items-center gap-3">
        <Settings size={28} color="var(--accent)" />
        Settings
      </h1>

      <div className="max-w-4xl">
        <section className="panel p-6 mb-6">
          <h2 className="flex items-center gap-2 text-lg font-semibold text-ink-0 mb-4">
            <Database size={20} color="var(--info)" />
            API Configuration
          </h2>
          <div className="space-y-4">
            <div>
              <label className="block text-sm text-ink-2 mb-2">Backend Endpoint</label>
              <input
                type="text"
                value={apiEndpoint}
                onChange={e => setApiEndpoint(e.target.value)}
                className="w-full h-10 px-4 bg-bg-2 border border-line-strong rounded text-sm text-ink-0 outline-none focus:border-accent transition-colors mono"
              />
              <p className="text-xs text-ink-3 mt-1">
                The URL of your backend analysis service
              </p>
            </div>
          </div>
        </section>

        <section className="panel p-6 mb-6">
          <h2 className="flex items-center gap-2 text-lg font-semibold text-ink-0 mb-4">
            <Bell size={20} color="var(--warn)" />
            Notifications
          </h2>
          <div className="space-y-4">
            <label className="flex items-center gap-3 cursor-pointer">
              <input
                type="checkbox"
                checked={notificationsEnabled}
                onChange={e => setNotificationsEnabled(e.target.checked)}
                className="w-4 h-4"
              />
              <div>
                <div className="text-sm text-ink-0">Enable notifications</div>
                <div className="text-xs text-ink-3">
                  Receive alerts for critical events and case updates
                </div>
              </div>
            </label>
            <label className="flex items-center gap-3 cursor-pointer">
              <input
                type="checkbox"
                checked={autoRefresh}
                onChange={e => setAutoRefresh(e.target.checked)}
                className="w-4 h-4"
              />
              <div>
                <div className="text-sm text-ink-0">Auto-refresh activity feed</div>
                <div className="text-xs text-ink-3">
                  Automatically update live activity feed
                </div>
              </div>
            </label>
            {autoRefresh && (
              <div>
                <label className="block text-sm text-ink-2 mb-2">Refresh interval (seconds)</label>
                <input
                  type="number"
                  value={refreshInterval}
                  onChange={e => setRefreshInterval(Number(e.target.value))}
                  min="1"
                  max="60"
                  className="w-32 h-10 px-4 bg-bg-2 border border-line-strong rounded text-sm text-ink-0 outline-none focus:border-accent transition-colors"
                />
              </div>
            )}
          </div>
        </section>

        <section className="panel p-6 mb-6">
          <h2 className="flex items-center gap-2 text-lg font-semibold text-ink-0 mb-4">
            <User size={20} color="var(--good)" />
            Profile
          </h2>
          <div className="space-y-4">
            <div>
              <label className="block text-sm text-ink-2 mb-2">Display Name</label>
              <input
                type="text"
                defaultValue="K. Ito"
                className="w-full h-10 px-4 bg-bg-2 border border-line-strong rounded text-sm text-ink-0 outline-none focus:border-accent transition-colors"
              />
            </div>
            <div>
              <label className="block text-sm text-ink-2 mb-2">Role</label>
              <input
                type="text"
                defaultValue="Senior Analyst"
                className="w-full h-10 px-4 bg-bg-2 border border-line-strong rounded text-sm text-ink-0 outline-none focus:border-accent transition-colors"
              />
            </div>
          </div>
        </section>

        <section className="panel p-6 mb-6">
          <h2 className="flex items-center gap-2 text-lg font-semibold text-ink-0 mb-4">
            <Key size={20} color="var(--crit)" />
            Security
          </h2>
          <div className="space-y-4">
            <button className="btn-secondary">Change Password</button>
            <div className="text-xs text-ink-3">
              Last password change: Never
            </div>
          </div>
        </section>

        <div className="flex gap-3">
          <button className="btn-primary flex items-center gap-2" onClick={handleSave}>
            <Save size={16} />
            Save Settings
          </button>
          <button className="btn-secondary">Reset to Defaults</button>
        </div>
      </div>
      </div>
    </main>
  );
}
