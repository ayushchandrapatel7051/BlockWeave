'use client';

import { Suspense, useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, BookOpen, Building2, ChevronRight, Network, Search } from 'lucide-react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { DataSource, formatDataTime } from '@/components/layout/DataSource';
import { WorkspaceHeader, WorkspaceMetrics } from '@/components/layout/WorkspaceHeader';
import { RegistrySource } from '@/components/providers/RegistrySource';
import apiClient, { type ProviderCoverage, type ProviderDetails, type ProviderDirectory } from '@/lib/api';
import styles from './page.module.css';

const pageSize = 20;
const number = new Intl.NumberFormat('en-US');
const chainNames: Record<string, string> = { ethereum: 'Ethereum', bitcoin: 'Bitcoin', tron: 'TRON' };

function label(value: string) {
  return chainNames[value] ?? value.replaceAll('_', ' ');
}

function coverage(provider: ProviderCoverage, chain: string) {
  const rows = chain ? [provider.chains[chain]].filter(Boolean) : Object.values(provider.chains);
  return rows.reduce((totals, row) => ({
    wallets: totals.wallets + row.wallet_count, verified: totals.verified + row.verified_count,
  }), { wallets: 0, verified: 0 });
}

function ProviderWallets({ provider, chain, onClose, headingRef }: {
  provider: ProviderCoverage;
  chain: string;
  onClose: () => void;
  headingRef: React.Ref<HTMLHeadingElement>;
}) {
  const [page, setPage] = useState(0);
  const [attempt, setAttempt] = useState(0);
  const query = `${attempt}:${page}`;
  const [result, setResult] = useState<{ query: string; data?: ProviderDetails }>();
  const data = result?.query === query ? result.data : undefined;
  const failed = result?.query === query && !data;

  useEffect(() => {
    const controller = new AbortController();
    apiClient.getProviderDetails(provider.name, controller.signal, { chain: chain || undefined, offset: page * pageSize, limit: pageSize })
      .then(data => { if (!controller.signal.aborted) setResult({ query, data }); })
      .catch(() => { if (!controller.signal.aborted) setResult({ query }); });
    return () => controller.abort();
  }, [provider.name, chain, page, query]);

  return (
    <section className={`panel ${styles.detail}`} aria-labelledby="provider-wallets-heading">
      <div className={styles.detailHeader}>
        <div>
          <h2 id="provider-wallets-heading" ref={headingRef} tabIndex={-1}>{provider.name}</h2>
          <p>{chain ? `${label(chain)} wallet registry` : 'Wallet registry'}</p>
        </div>
        <button className="mini-button" onClick={onClose}><ArrowLeft size={13} aria-hidden="true" /> Directory</button>
      </div>
      {failed ? (
        <div className="workspace-empty" role="alert">
          <strong>Could not load wallet records</strong>
          <button className="btn-secondary" onClick={() => setAttempt(value => value + 1)}>Retry</button>
        </div>
      ) : !data ? <p className={styles.detailStatus} role="status">Loading wallet records…</p> : (
        <>
          <div className={styles.walletSummary}>
            <span>{number.format(data.wallet_count)} registered {data.wallet_count === 1 ? 'address' : 'addresses'}</span>
            {data.last_verified && <span>Latest recorded verification <time dateTime={data.last_verified}>{formatDataTime(data.last_verified)}</time></span>}
          </div>
          <ul className={styles.wallets} aria-label={`${provider.name} wallet addresses`}>
            {data.wallets.map(wallet => (
              <li key={wallet.id}>
                <div className={styles.walletMeta}>
                  <span className="chain mono">{label(wallet.chain)}</span>
                  {wallet.address_type && wallet.address_type !== 'unknown' && <span className="capitalize">{label(wallet.address_type)}</span>}
                  <span className={wallet.verified ? 'text-good' : 'text-ink-2'}>{wallet.verified ? 'Registry verified' : 'Public label'}</span>
                  {wallet.flags.length > 0 && <span className="text-crit" title={wallet.flags.map(flag => flag.kind || flag.label).join(', ')}>{wallet.flags.length} address {wallet.flags.length === 1 ? 'flag' : 'flags'}</span>}
                </div>
                <code>{wallet.address}</code>
                <div className={styles.walletActions}>
                  <RegistrySource source={wallet.source} />
                  {wallet.chain === 'ethereum' && <Link href={`/graph?${new URLSearchParams({ wallet: wallet.address })}`} className="mini-button"><Network size={13} aria-hidden="true" /> Open in Graph</Link>}
                </div>
              </li>
            ))}
          </ul>
          {data.wallet_count > pageSize && (
            <div className={styles.pagination}>
              <button className="mini-button" disabled={page === 0} onClick={() => setPage(value => value - 1)}><ArrowLeft size={13} aria-hidden="true" /> Previous</button>
              <span className="mono">{page * pageSize + 1}–{Math.min(data.wallet_count, (page + 1) * pageSize)} of {number.format(data.wallet_count)}</span>
              <button className="mini-button" disabled={(page + 1) * pageSize >= data.wallet_count} onClick={() => setPage(value => value + 1)}>Next <ArrowRight size={13} aria-hidden="true" /></button>
            </div>
          )}
        </>
      )}
    </section>
  );
}

function KnowledgeDirectory() {
  const searchParams = useSearchParams();
  const [portfolio, setPortfolio] = useState<ProviderDirectory>();
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [query, setQuery] = useState('');
  const [chain, setChain] = useState('');
  const [sort, setSort] = useState('wallets');
  const headingRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    apiClient.listProviders(controller.signal)
      .then(data => { if (!controller.signal.aborted) setPortfolio(data); })
      .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [attempt]);

  const allProviders = portfolio?.providers ?? [];
  const providerParam = searchParams.get('provider')?.toLowerCase();
  const selected = allProviders.find(provider => [provider.name, ...provider.aliases].some(name => name.toLowerCase() === providerParam));
  const detailChain = selected && chain && selected.chains[chain] ? chain : '';
  const chains = [...new Set(allProviders.flatMap(provider => Object.keys(provider.chains)))].sort();
  const search = query.trim().toLowerCase();
  const visible = allProviders.filter(provider => (!chain || provider.chains[chain])
    && [provider.name, ...provider.aliases].some(name => name.toLowerCase().includes(search)))
    .map(provider => ({ ...provider, ...coverage(provider, chain) }))
    .sort((a, b) => (sort === 'wallets' ? b.wallets - a.wallets : 0) || a.name.localeCompare(b.name));
  const totals = visible.reduce((sum, provider) => ({ wallets: sum.wallets + provider.wallets, verified: sum.verified + provider.verified }), { wallets: 0, verified: 0 });

  function openProvider(name?: string) {
    window.history.pushState(null, '', name ? `/knowledge?${new URLSearchParams({ provider: name })}` : '/knowledge');
    window.requestAnimationFrame(() => {
      headingRef.current?.focus({ preventScroll: true });
      if (window.matchMedia('(max-width: 58rem)').matches) headingRef.current?.scrollIntoView({ block: 'start' });
    });
  }

  return (
    <main className="workspace-page custom-scrollbar">
      <div className="workspace-content">
        <WorkspaceHeader icon={BookOpen} title="Knowledge Base" description="Find exchange wallets, check attribution sources, and open addresses for investigation." />
        {failed ? (
          <div className="panel workspace-empty p-8" role="alert">
            <strong>Could not reach the provider registry</strong>
            <button className="btn-secondary" onClick={() => { setFailed(false); setAttempt(value => value + 1); }}>Retry</button>
          </div>
        ) : !portfolio ? <p className="panel workspace-empty" role="status">Loading the provider registry…</p> : (
          <>
            <DataSource source="VASP address registry" updatedAt={portfolio.checked_at} detail="Wallet counts reflect stored records. Each wallet shows its label source." />
            <WorkspaceMetrics metrics={[
              { label: 'Providers shown', value: visible.length },
              { label: 'Registered wallets', value: number.format(totals.wallets) },
              { label: 'Registry verified', value: number.format(totals.verified), tone: 'good' },
              { label: 'Networks covered', value: chain ? 1 : chains.length },
            ]} />

            <div className={styles.workspace}>
              <section className={`panel ${styles.directory}`} aria-labelledby="provider-directory-heading">
                <div className={styles.detailHeader}>
                  <h2 id="provider-directory-heading" ref={selected ? undefined : headingRef} tabIndex={-1}>Provider directory</h2>
                  <span className="chain mono">{visible.length} SHOWN</span>
                </div>
                <div className={styles.filters}>
                  <div className="workspace-search">
                    <Search size={15} aria-hidden="true" />
                    <input type="search" className="themed-input" aria-label="Search service providers" placeholder="Find an exchange…" value={query} onChange={event => setQuery(event.target.value)} />
                  </div>
                  <select className="themed-select" value={chain} onChange={event => setChain(event.target.value)} aria-label="Filter by network">
                    <option value="">All networks</option>
                    {chains.map(network => <option key={network} value={network}>{label(network)}</option>)}
                  </select>
                  <select className="themed-select" value={sort} onChange={event => setSort(event.target.value)} aria-label="Sort providers">
                    <option value="wallets">Most wallets</option>
                    <option value="name">Name A–Z</option>
                  </select>
                </div>
                {visible.length ? (
                  <ul aria-label="Service providers" className={styles.providers}>
                    {visible.map(provider => (
                      <li key={provider.name}>
                        <button type="button" className={styles.row} aria-pressed={selected?.name === provider.name} onClick={() => openProvider(provider.name)}>
                          <Building2 size={16} aria-hidden="true" className={styles.providerIcon} />
                          <span className={styles.providerName}>
                            <strong>{provider.name}</strong>
                            <small>{[...provider.types.map(label), ...provider.aliases.slice(0, 1)].join(' · ') || 'Service provider'}</small>
                          </span>
                          <span className={styles.coverage}><span className="mono">{number.format(provider.wallets)}</span><small>{provider.wallets === 1 ? 'wallet' : 'wallets'}</small></span>
                          <ChevronRight size={15} aria-hidden="true" className="text-ink-2" />
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : <div className="workspace-empty p-5"><strong>{allProviders.length ? 'No providers match your filters' : 'The provider registry is empty'}</strong>
                  {allProviders.length > 0 && <button className="btn-secondary" onClick={() => { setQuery(''); setChain(''); }}>Clear filters</button>}
                </div>}
              </section>
              {selected ? <ProviderWallets key={`${selected.name}:${detailChain}`} provider={selected} chain={detailChain} onClose={() => openProvider()} headingRef={headingRef} />
                : <aside className={`panel ${styles.guide}`} aria-label="Provider lookup">
                  <Building2 size={23} aria-hidden="true" />
                  <h2>{providerParam ? 'Provider has no registry wallets' : 'Select a provider'}</h2>
                  <p>{providerParam ? 'Try another name in the directory.' : 'Review wallet labels and their sources, or open an Ethereum address in Graph.'}</p>
                  <Link href="/map" className="btn-secondary">Open VASP Map <ArrowRight size={14} aria-hidden="true" /></Link>
                </aside>}
            </div>
          </>
        )}
      </div>
    </main>
  );
}

export default function KnowledgePage() {
  return <Suspense fallback={<main className="workspace-page empty-state">Loading provider directory…</main>}><KnowledgeDirectory /></Suspense>;
}
