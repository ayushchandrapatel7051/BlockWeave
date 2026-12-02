'use client';

import { Settings, Save, Database, Key, Bell, User } from 'lucide-react';
import { useState } from 'react';
import { WorkspaceHeader } from '@/components/layout/WorkspaceHeader';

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
    <main className="workspace-page workspace-narrow custom-scrollbar">
      <div className="workspace-content">
        <WorkspaceHeader
          icon={Settings}
          title="Settings"
          description="Set your workspace, profile, and notification preferences."
        />
        <div className="grid gap-4 sm:grid-cols-2">
          <section className="panel p-5">
            <h2 className="flex items-center gap-2 text-base font-semibold text-ink-0 mb-4">
              <Database size={20} color="var(--info)" />
              API Configuration
            </h2>
            <div className="space-y-4">
              <div>
                <label htmlFor="api-endpoint" className="block text-sm text-ink-1 mb-2">
                  Backend Endpoint
                </label>
                <input
                  id="api-endpoint"
                  type="text"
                  value={apiEndpoint}
                  onChange={e => setApiEndpoint(e.target.value)}
                  className="themed-input w-full mono"
                />
                <p className="text-xs text-ink-3 mt-1">The URL of your backend analysis service</p>
              </div>
            </div>
          </section>

          <section className="panel p-5">
            <h2 className="flex items-center gap-2 text-base font-semibold text-ink-0 mb-4">
              <Bell size={20} color="var(--warn)" />
              Notifications
            </h2>
            <div className="space-y-4">
              <label className="flex items-center gap-3 cursor-pointer">
                <input
                  type="checkbox"
                  checked={notificationsEnabled}
                  onChange={e => setNotificationsEnabled(e.target.checked)}
                  className="size-4 accent-accent"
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
                  className="size-4 accent-accent"
                />
                <div>
                  <div className="text-sm text-ink-0">Auto-refresh activity feed</div>
                  <div className="text-xs text-ink-3">Automatically update live activity feed</div>
                </div>
              </label>
              {autoRefresh && (
                <div>
                  <label htmlFor="refresh-interval" className="block text-sm text-ink-1 mb-2">
                    Refresh interval (seconds)
                  </label>
                  <input
                    id="refresh-interval"
                    type="number"
                    value={refreshInterval}
                    onChange={e => setRefreshInterval(Number(e.target.value))}
                    min="1"
                    max="60"
                    className="themed-input w-32"
                  />
                </div>
              )}
            </div>
          </section>

          <section className="panel p-5">
            <h2 className="flex items-center gap-2 text-base font-semibold text-ink-0 mb-4">
              <User size={20} color="var(--good)" />
              Profile
            </h2>
            <div className="space-y-4">
              <div>
                <label htmlFor="display-name" className="block text-sm text-ink-1 mb-2">
                  Display Name
                </label>
                <input id="display-name" type="text" defaultValue="K. Ito" className="themed-input w-full" />
              </div>
              <div>
                <label htmlFor="profile-role" className="block text-sm text-ink-1 mb-2">
                  Role
                </label>
                <input
                  id="profile-role"
                  type="text"
                  defaultValue="Senior Analyst"
                  className="themed-input w-full"
                />
              </div>
            </div>
          </section>

          <section className="panel p-5">
            <h2 className="flex items-center gap-2 text-base font-semibold text-ink-0 mb-4">
              <Key size={20} color="var(--crit)" />
              Security
            </h2>
            <div className="space-y-4">
              <button className="btn-secondary">Change Password</button>
              <div className="text-xs text-ink-3">Last password change: Never</div>
            </div>
          </section>
        </div>
        <div className="workspace-actions mt-5">
          <button className="btn-primary flex items-center gap-2" onClick={handleSave}>
            <Save size={16} />
            Save Settings
          </button>
          <button className="btn-secondary">Reset to Defaults</button>
        </div>
      </div>
    </main>
  );
}
