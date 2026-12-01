'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { Bell, ChevronDown, CircleHelp, Search } from 'lucide-react';
import { usePathname } from 'next/navigation';
import NotificationsPanel from '@/components/ui/NotificationsPanel';
import HelpModal from '@/components/ui/HelpModal';
import UserMenu from '@/components/ui/UserMenu';
import apiClient from '@/lib/api';
import WorkspaceSearch from './WorkspaceSearch';
import { isWorkspacePath, overview, settings, workspaceGroups } from './workspace-navigation';
import styles from './workspace-shell.module.css';

function Logo() {
  return (
    <svg className="brand-mark" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M12 2 22 8v8l-10 6L2 16V8l10-6Z" stroke="currentColor" strokeWidth="1.4" />
      <path d="M12 2v20M2 8l20 8M22 8 2 16" stroke="currentColor" strokeWidth=".6" opacity=".6" />
      <circle cx="12" cy="12" r="2.2" fill="currentColor" />
    </svg>
  );
}

function WorkspaceNavigation() {
  const pathname = usePathname();
  const navRef = useRef<HTMLElement>(null);
  const triggerRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const [openGroup, setOpenGroup] = useState<string | null>(null);

  useEffect(() => {
    if (!openGroup) return;
    function outsideClick(event: PointerEvent) {
      if (event.target instanceof Node && !navRef.current?.contains(event.target)) setOpenGroup(null);
    }
    document.addEventListener('pointerdown', outsideClick);
    return () => document.removeEventListener('pointerdown', outsideClick);
  }, [openGroup]);

  return (
    <nav ref={navRef} className={styles.navigation} aria-label="Primary navigation" onBlur={event => {
      if (!event.currentTarget.contains(event.relatedTarget)) setOpenGroup(null);
    }} onKeyDown={event => {
      if (event.key === 'Escape' && openGroup) {
        setOpenGroup(null);
        triggerRefs.current[openGroup]?.focus();
      }
    }}>
      <Link href="/" className={styles.navTrigger} aria-current={pathname === '/' ? 'page' : undefined} onClick={() => setOpenGroup(null)}>Overview</Link>
      {workspaceGroups.map((group, index) => {
        const expanded = openGroup === group.label;
        const active = group.items.find(item => isWorkspacePath(pathname, item.href));
        return (
          <div key={group.label} className={styles.navGroup}>
            <button ref={element => { triggerRefs.current[group.label] = element; }} type="button" className={styles.navTrigger}
              aria-expanded={expanded} aria-controls={`workspace-nav-${index}`} data-active={!!active}
              onClick={() => setOpenGroup(expanded ? null : group.label)}>
              {group.label}<ChevronDown size={13} aria-hidden="true" />
            </button>
            <ul id={`workspace-nav-${index}`} className={styles.navMenu} hidden={!expanded}>
              {group.items.map(item => (
                <li key={item.href}>
                  <Link href={item.href} aria-current={active === item ? 'page' : undefined} onClick={() => setOpenGroup(null)}>
                    <item.Icon size={16} aria-hidden="true" /> {item.label}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </nav>
  );
}

function Topbar({
  onCommand, onNotifications, onHelp, onUserMenu,
}: {
  onCommand: () => void;
  onNotifications: () => void;
  onHelp: () => void;
  onUserMenu: () => void;
}) {
  const pathname = usePathname();
  return (
    <header className="ax-topbar">
      <Link href="/" className="brand" aria-label="AXIOM home">
        <Logo />
        <span className="brand-name">AXIOM</span>
        <span className="brand-sub mono">SAHYOG · IND-CERT</span>
      </Link>
      <WorkspaceNavigation key={pathname} />
      <button type="button" className="command-button" aria-label="Open search" aria-haspopup="dialog" onClick={onCommand}>
        <Search size={15} aria-hidden="true" />
        <span>Search wallets, cases, providers…</span>
        <kbd className="kbd">Ctrl K</kbd>
      </button>
      <div className="top-actions">
        <button type="button" className="icon-button" aria-label="Alerts" onClick={onNotifications}><Bell size={16} /></button>
        <button type="button" className="icon-button" aria-label="Help" onClick={onHelp}><CircleHelp size={16} /></button>
        <Link href={settings.href} className={`icon-button ${styles.mobileSettings}`} aria-label="Settings"><settings.Icon size={16} /></Link>
        <button type="button" className="avatar" aria-label="User menu" onClick={onUserMenu}>KI</button>
      </div>
    </header>
  );
}

function Rail() {
  const pathname = usePathname();
  const current = workspaceGroups.find(group => group.items.some(item => isWorkspacePath(pathname, item.href)));
  const items = current?.items ?? [overview, workspaceGroups[0].items[0], workspaceGroups[1].items[0], workspaceGroups[2].items[0]];

  return (
    <nav className="rail" aria-label={current ? `${current.label} shortcuts` : 'Workspace shortcuts'}>
      {items.map(item => {
        const active = isWorkspacePath(pathname, item.href);
        return (
          <Link className={`rail-button ${active ? 'active' : ''}`} key={item.href} aria-label={item.label}
            aria-current={active ? 'page' : undefined} title={item.label} href={item.href}>
            <item.Icon size={17} aria-hidden="true" />
          </Link>
        );
      })}
      <div className="rail-spacer" />
      <Link className={`rail-button ${pathname === settings.href ? 'active' : ''}`} aria-current={pathname === settings.href ? 'page' : undefined}
        aria-label="Settings" title="Settings" href={settings.href}><settings.Icon size={16} aria-hidden="true" /></Link>
    </nav>
  );
}

function StatusBar() {
  const [now, setNow] = useState<Date | null>(null);
  const [connected, setConnected] = useState<boolean>();
  useEffect(() => {
    setNow(new Date());
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);
  useEffect(() => {
    let live = true;
    function checkApi() {
      apiClient.healthCheck().then(() => { if (live) setConnected(true); }).catch(() => { if (live) setConnected(false); });
    }
    checkApi();
    const id = window.setInterval(checkApi, 30000);
    return () => { live = false; window.clearInterval(id); };
  }, []);

  return (
    <footer className="status-bar mono">
      <span className={styles.serviceStatus} data-status={connected === undefined ? 'checking' : connected ? 'online' : 'offline'}>
        {connected === undefined ? 'CHECKING API' : connected ? 'API CONNECTED' : 'API UNAVAILABLE'}
      </span>
      <span>ETHEREUM MAINNET</span>
      <div className="status-right"><span>{now ? `${now.toISOString().replace('T', ' ').slice(0, 19)} UTC` : '— --:--:-- UTC'}</span></div>
    </footer>
  );
}

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const [commandOpen, setCommandOpen] = useState(false);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);

  useEffect(() => {
    function keyDown(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setCommandOpen(value => !value);
      }
      if (event.key === 'Escape') {
        setNotificationsOpen(false);
        setHelpOpen(false);
        setUserMenuOpen(false);
      }
    }
    window.addEventListener('keydown', keyDown);
    return () => window.removeEventListener('keydown', keyDown);
  }, []);

  return (
    <div className="ax-app">
      <Topbar onCommand={() => setCommandOpen(true)} onNotifications={() => setNotificationsOpen(true)}
        onHelp={() => setHelpOpen(true)} onUserMenu={() => setUserMenuOpen(true)} />
      <Rail />
      {children}
      <StatusBar />
      {commandOpen && <WorkspaceSearch onDismiss={() => setCommandOpen(false)} />}
      <NotificationsPanel isOpen={notificationsOpen} onClose={() => setNotificationsOpen(false)} />
      <HelpModal isOpen={helpOpen} onClose={() => setHelpOpen(false)} />
      <UserMenu isOpen={userMenuOpen} onClose={() => setUserMenuOpen(false)} />
    </div>
  );
}
