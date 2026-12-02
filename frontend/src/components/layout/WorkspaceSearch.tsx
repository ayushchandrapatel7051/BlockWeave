'use client';

import { useEffect, useId, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { ArrowUpRight, BriefcaseBusiness, Building2, Search, Wallet, X } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import apiClient, { type WorkspaceSearchResults } from '@/lib/api';
import { overview, settings, workspaceGroups } from './workspace-navigation';
import styles from './workspace-shell.module.css';

type Entry = { label: string; detail: string; href: string; Icon: LucideIcon };
type ResultGroup = { label: string; entries: Entry[] };
type SearchResponse = { query: string; data?: WorkspaceSearchResults };

const pages = [
  { ...overview, detail: 'Workspace' },
  ...workspaceGroups.flatMap(group => group.items.map(item => ({ ...item, detail: group.label }))),
  { ...settings, detail: 'Workspace' },
];

export default function WorkspaceSearch({ onDismiss }: { onDismiss: () => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const listId = useId();
  const router = useRouter();
  const [value, setValue] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const [response, setResponse] = useState<SearchResponse>();
  const query = value.trim();
  const lowered = query.toLowerCase();
  const results = response?.query === query ? response.data : undefined;
  const waiting = query.length >= 2 && response?.query !== query;
  const offline = query.length >= 2 && response?.query === query && !results;

  useEffect(() => {
    const dialog = dialogRef.current;
    const opener = document.activeElement;
    dialog?.showModal();
    inputRef.current?.focus();
    return () => {
      dialog?.close();
      if (opener instanceof HTMLElement) opener.focus();
    };
  }, []);

  useEffect(() => {
    if (query.length < 2) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      apiClient.searchWorkspace(query, controller.signal)
        .then(data => { if (!controller.signal.aborted) setResponse({ query, data }); })
        .catch(() => {
          if (!controller.signal.aborted) setResponse({ query });
        });
    }, 230);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [query]);

  const groups: ResultGroup[] = [];
  const walletEntries: Entry[] = (results?.wallets ?? []).map(wallet => ({
    label: wallet.label || wallet.address,
    detail: wallet.label ? wallet.address : `${wallet.chain} · ${wallet.analysis_id ? 'Saved analysis' : 'Watchlist'}`,
    href: wallet.analysis_id ? `/graph?analysis=${encodeURIComponent(wallet.analysis_id)}` : `/graph?wallet=${encodeURIComponent(wallet.address)}`,
    Icon: Wallet,
  }));
  if (/^0x[0-9a-f]{40}$/i.test(query) && !results?.wallets.some(wallet => wallet.address.toLowerCase() === lowered)) {
    walletEntries.push({ label: 'Analyze Ethereum wallet', detail: query, href: `/graph?wallet=${encodeURIComponent(query)}`, Icon: Wallet });
  }
  if (walletEntries.length) groups.push({ label: 'Wallets', entries: walletEntries });
  if (results?.cases.length) groups.push({
    label: 'Cases',
    entries: results.cases.map(record => ({
      label: record.number, detail: record.title, href: `/cases/${encodeURIComponent(record.id)}`, Icon: BriefcaseBusiness,
    })),
  });
  if (results?.providers.length) groups.push({
    label: 'Service providers',
    entries: results.providers.map(provider => ({
      label: provider.name,
      detail: `Provider registry · ${provider.address}`,
      href: `/graph?wallet=${encodeURIComponent(provider.address)}`,
      Icon: Building2,
    })),
  });
  const matchedPages = query
    ? pages.filter(page => `${page.label} ${page.detail}`.toLowerCase().includes(lowered))
    : pages.filter(page => ['/', '/cases', '/graph', '/watchlist'].includes(page.href));
  if (matchedPages.length) groups.push({ label: 'Pages', entries: matchedPages });
  const entries = groups.flatMap(group => group.entries);
  const selectedIndex = Math.min(activeIndex, entries.length - 1);

  function open(entry: Entry) {
    onDismiss();
    router.push(entry.href);
  }

  return (
    <dialog ref={dialogRef} className={styles.searchDialog} aria-label="Search workspace"
      onCancel={event => { event.preventDefault(); onDismiss(); }}
      onClick={event => { if (event.target === event.currentTarget) onDismiss(); }}>
      <div className={styles.searchContent}>
        <div className={styles.searchField}>
          <Search size={20} aria-hidden="true" />
          <input
            ref={inputRef}
            role="combobox"
            aria-label="Search wallets, cases, providers, or pages"
            aria-expanded={entries.length > 0}
            aria-controls={listId}
            aria-autocomplete="list"
            aria-activedescendant={selectedIndex >= 0 ? `${listId}-${selectedIndex}` : undefined}
            placeholder="Search wallets, cases, providers…"
            maxLength={128}
            value={value}
            onChange={event => {
              setValue(event.target.value);
              if (event.target.value.trim() !== query) setResponse(undefined);
              setActiveIndex(0);
              listRef.current?.scrollTo({ top: 0 });
            }}
            onKeyDown={event => {
              if (event.nativeEvent.isComposing) return;
              if (event.key === 'Enter' && entries[selectedIndex]) {
                event.preventDefault();
                open(entries[selectedIndex]);
              }
              if ((event.key === 'ArrowDown' || event.key === 'ArrowUp') && entries.length) {
                event.preventDefault();
                const next = (selectedIndex + (event.key === 'ArrowDown' ? 1 : -1) + entries.length) % entries.length;
                setActiveIndex(next);
                document.getElementById(`${listId}-${next}`)?.scrollIntoView({ block: 'nearest' });
              }
            }}
          />
          <button type="button" className="icon-button" aria-label="Close search" onClick={onDismiss}><X size={17} /></button>
        </div>
        {(waiting || offline || !entries.length) && (
          <p className={styles.searchStatus} role="status">
            {waiting ? 'Searching workspace records…'
              : offline ? 'Workspace records are unavailable.'
                : query.length === 1 ? 'Enter at least two characters to search records.' : 'No matches found.'}
          </p>
        )}
        <div id={listId} ref={listRef} role="listbox" aria-label="Search results" className={styles.searchResults} hidden={!entries.length}>
          {groups.map(group => (
            <div key={group.label} role="group" aria-label={group.label} className={styles.resultGroup}>
              <div className={styles.resultLabel} aria-hidden="true">{group.label}</div>
              {group.entries.map(entry => {
                const index = entries.indexOf(entry);
                return (
                  <div key={entry.label + entry.href} role="option" id={`${listId}-${index}`} aria-selected={index === selectedIndex}
                    className={styles.resultRow} onMouseDown={event => event.preventDefault()} onClick={() => open(entry)}>
                    <span className={styles.resultIcon}><entry.Icon size={16} aria-hidden="true" /></span>
                    <span className={styles.resultText}><strong>{entry.label}</strong><small>{entry.detail}</small></span>
                    <ArrowUpRight size={15} aria-hidden="true" />
                  </div>
                );
              })}
            </div>
          ))}
        </div>
        <div className={styles.searchHint}><span><kbd className="kbd">↑</kbd> <kbd className="kbd">↓</kbd> Navigate</span><span><kbd className="kbd">Enter</kbd> Open</span></div>
      </div>
    </dialog>
  );
}
