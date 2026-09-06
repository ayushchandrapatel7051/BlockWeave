'use client';

import { User, Settings, LogOut, Moon, Sun, HelpCircle } from 'lucide-react';
import { useState } from 'react';

interface UserMenuProps {
  isOpen: boolean;
  onClose: () => void;
}

export default function UserMenu({ isOpen, onClose }: UserMenuProps) {
  const [theme, setTheme] = useState<'dark' | 'light'>('dark');

  const toggleTheme = () => {
    setTheme(prev => (prev === 'dark' ? 'light' : 'dark'));
    // TODO: Implement actual theme switching
  };

  if (!isOpen) return null;

  return (
    <>
      <div
        className="fixed inset-0 z-40"
        onClick={onClose}
      />
      <div className="fixed right-4 top-16 z-50 w-64 panel border border-line-strong rounded-lg shadow-2xl">
        <div className="p-4 border-b border-line">
          <div className="flex items-center gap-3">
            <span className="avatar text-base">KI</span>
            <div>
              <div className="font-semibold text-sm text-ink-0">K. Ito</div>
              <div className="text-xs text-ink-3">Senior Analyst</div>
            </div>
          </div>
        </div>

        <div className="py-2">
          <button
            className="w-full flex items-center gap-3 px-4 py-2 hover:bg-bg-2 transition-colors text-left"
            onClick={onClose}
          >
            <User size={16} color="var(--ink-2)" />
            <span className="text-sm text-ink-1">Profile</span>
          </button>

          <button
            className="w-full flex items-center gap-3 px-4 py-2 hover:bg-bg-2 transition-colors text-left"
            onClick={onClose}
          >
            <Settings size={16} color="var(--ink-2)" />
            <span className="text-sm text-ink-1">Settings</span>
          </button>

          <button
            className="w-full flex items-center gap-3 px-4 py-2 hover:bg-bg-2 transition-colors text-left"
            onClick={onClose}
          >
            <HelpCircle size={16} color="var(--ink-2)" />
            <span className="text-sm text-ink-1">Help & Documentation</span>
          </button>

          <button
            className="w-full flex items-center justify-between px-4 py-2 hover:bg-bg-2 transition-colors text-left"
            onClick={toggleTheme}
          >
            <div className="flex items-center gap-3">
              {theme === 'dark' ? (
                <Moon size={16} color="var(--ink-2)" />
              ) : (
                <Sun size={16} color="var(--ink-2)" />
              )}
              <span className="text-sm text-ink-1">Theme</span>
            </div>
            <span className="text-xs text-ink-3 capitalize">{theme}</span>
          </button>
        </div>

        <div className="border-t border-line py-2">
          <button
            className="w-full flex items-center gap-3 px-4 py-2 hover:bg-bg-2 transition-colors text-left text-crit"
            onClick={() => {
              // TODO: Implement logout
              onClose();
            }}
          >
            <LogOut size={16} />
            <span className="text-sm">Log out</span>
          </button>
        </div>
      </div>
    </>
  );
}
