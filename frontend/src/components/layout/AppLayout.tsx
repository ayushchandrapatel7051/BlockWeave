'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { Bell, BookOpen, BriefcaseBusiness, CircleHelp, Cpu, Eye, List, Map, Network, Search, Settings } from 'lucide-react';
import { useRouter, usePathname } from 'next/navigation';
import NotificationsPanel from '@/components/ui/NotificationsPanel';
import HelpModal from '@/components/ui/HelpModal';
import UserMenu from '@/components/ui/UserMenu';

function Logo() {
  return (
    <svg className="brand-mark" viewBox="0 0 24 24" fill="none">
      <path d="M12 2 22 8v8l-10 6L2 16V8l10-6Z" stroke="currentColor" strokeWidth="1.4" />
      <path d="M12 2v20M2 8l20 8M22 8 2 16" stroke="currentColor" strokeWidth=".6" opacity=".6" />
      <circle cx="12" cy="12" r="2.2" fill="currentColor" />
    </svg>
  );
}

function Topbar({
  onCommand,
  onNotifications,
  onHelp,
  onUserMenu,
}: {
  onCommand: () => void;
  onNotifications: () => void;
  onHelp: () => void;
  onUserMenu: () => void;
}) {
  const pathname = usePathname();
  const navItems = [
    { label: 'Overview', path: '/' },
    { label: 'Cases', path: '/cases' },
    { label: 'Graph', path: '/graph' },
    { label: 'Big Data & ML', path: '/bigdata' },
    { label: 'Map', path: '/map' },
    { label: 'Feeds', path: '/feeds' },
    { label: 'Analytics', path: '/analytics' },
    { label: 'Reports', path: '/reports' },
  ];

  return (
    <header className="ax-topbar">
      <div className="brand">
        <Logo />
        <span className="brand-name">AXIOM</span>
        <span className="brand-sub mono">SAHYOG · IND-CERT</span>
      </div>
      <nav className="nav">
        {navItems.map(item => (
          <Link key={item.label} className={pathname === item.path ? 'active' : ''} href={item.path}>
            {item.label}
          </Link>
        ))}
      </nav>
      <button className="command-button" onClick={onCommand}>
        <Search size={13} />
        <span>Search wallets, cases, VASPs...</span>
        <kbd className="kbd">Ctrl K</kbd>
      </button>
      <div className="top-actions">
        <button className="icon-button" aria-label="Alerts" onClick={onNotifications}>
          <Bell size={15} />
          <i className="alert-dot" />
        </button>
        <button className="icon-button" aria-label="Help" onClick={onHelp}>
          <CircleHelp size={15} />
        </button>
        <span className="avatar" onClick={onUserMenu} style={{ cursor: 'pointer' }}>
          KI
        </span>
      </div>
    </header>
  );
}

function Rail() {
  const router = useRouter();
  const pathname = usePathname();

  const items = [
    { Icon: BriefcaseBusiness, badge: '12', path: '/', label: 'Overview' },
    { Icon: Network, badge: '', path: '/graph', label: 'Graph' },
    { Icon: Cpu, badge: '', path: '/bigdata', label: 'Big Data & ML Intelligence' },
    { Icon: Map, badge: '', path: '/map', label: 'Map' },
    { Icon: List, badge: '', path: '/cases', label: 'Cases' },
    { Icon: Eye, badge: '3', path: '/watchlist', label: 'Watchlist' },
    { Icon: BookOpen, badge: '', path: '/knowledge', label: 'Knowledge' },
  ];

  return (
    <aside className="rail">
      {items.map((item, i) => (
        <button
          className={`rail-button ${pathname === item.path ? 'active' : ''}`}
          key={i}
          aria-label={item.label}
          onClick={() => router.push(item.path)}
        >
          <item.Icon size={16} />
          {item.badge && <small>{item.badge}</small>}
        </button>
      ))}
      <div className="rail-separator" />
      <div className="rail-spacer" />
      <button className="rail-button" aria-label="Settings" onClick={() => router.push('/settings')}>
        <Settings size={16} />
      </button>
    </aside>
  );
}

function StatusBar() {
  // Time is client-only: `new Date()` during SSR renders the server clock,
  // which never matches the first client render (hydration mismatch).
  // Render a stable placeholder until the effect sets the real time.
  const [now, setNow] = useState<Date | null>(null);
  useEffect(() => {
    setNow(new Date());
    const id = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, []);
  return (
    <footer className="status-bar mono">
      <span className="status-live">● LIVE</span>
      <span>ETHEREUM MAINNET</span>
      <span>ETHERSCAN V2</span>
      <span>OFAC + EXPLOIT INTEL</span>
      <div className="status-right">
        <span>SAHYOG sync 2s</span>
        <span>MODEL v4 ENSEMBLE</span>
        <span>
          {now ? `${now.toISOString().replace('T', ' ').slice(0, 19)} UTC` : '— --:--:-- UTC'}
        </span>
      </div>
    </footer>
  );
}

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const [commandOpen, setCommandOpen] = useState(false);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);

  useEffect(() => {
    const fn = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setCommandOpen(value => !value);
      }
      if (e.key === 'Escape') {
        setCommandOpen(false);
        setNotificationsOpen(false);
        setHelpOpen(false);
        setUserMenuOpen(false);
      }
    };
    window.addEventListener('keydown', fn);
    return () => window.removeEventListener('keydown', fn);
  }, []);

  return (
    <div className="ax-app">
      <Topbar
        onCommand={() => setCommandOpen(true)}
        onNotifications={() => setNotificationsOpen(true)}
        onHelp={() => setHelpOpen(true)}
        onUserMenu={() => setUserMenuOpen(true)}
      />
      <Rail />
      {children}
      <StatusBar />

      {commandOpen && (
        <div
          onClick={() => setCommandOpen(false)}
          style={{
            position: 'fixed',
            inset: 0,
            zIndex: 40,
            background: 'rgba(0,0,0,.65)',
            display: 'grid',
            placeItems: 'start center',
            paddingTop: '12vh',
          }}
        >
          <div
            onClick={event => event.stopPropagation()}
            className="panel"
            style={{
              width: 'min(640px, 90vw)',
              border: '1px solid var(--line-strong)',
              borderRadius: 8,
            }}
          >
            <div
              style={{
                display: 'flex',
                gap: 10,
                padding: 16,
                borderBottom: '1px solid var(--line)',
              }}
            >
              <Search size={16} />
              <input
                autoFocus
                placeholder="Search wallets, cases, VASPs, actions..."
                style={{
                  flex: 1,
                  background: 'none',
                  border: 0,
                  outline: 0,
                  color: 'var(--ink-0)',
                }}
              />
              <kbd className="kbd">ESC</kbd>
            </div>
            <div className="section-pad mono" style={{ color: 'var(--ink-2)' }}>
              Recent
              <br />
              <br />
              Analyze wallet network
              <br />
              Open case 2026-CR-0891
              <br />
              Export investigation report
            </div>
          </div>
        </div>
      )}

      <NotificationsPanel isOpen={notificationsOpen} onClose={() => setNotificationsOpen(false)} />
      <HelpModal isOpen={helpOpen} onClose={() => setHelpOpen(false)} />
      <UserMenu isOpen={userMenuOpen} onClose={() => setUserMenuOpen(false)} />
    </div>
  );
}
