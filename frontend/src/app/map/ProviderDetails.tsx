'use client';

import { useEffect, useState } from 'react';
import { ArrowUpRight, Landmark, Network, TriangleAlert } from 'lucide-react';
import Link from 'next/link';
import { formatDataTime } from '@/components/layout/DataSource';
import { RegistrySource } from '@/components/providers/RegistrySource';
import { WatchWalletButton } from '@/components/watchlist/WatchWalletButton';
import apiClient, { type ProviderDetails as ProviderRecords } from '@/lib/api';
import { formatVolume, riskLevels, type MapProvider, type MapView } from './map-data';
import { locationLabel } from './provider-geography';
import styles from './page.module.css';

const caseLabels = { open: 'Active', investigation: 'In progress', closed: 'Closed' };

export default function ProviderDetails({ provider, view }: { provider: MapProvider; view: MapView }) {
  const sample = view === 'sample';
  const [records, setRecords] = useState<ProviderRecords>();
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [walletId, setWalletId] = useState('');
  const wallet = records?.wallets.find(item => String(item.id) === walletId) ?? records?.wallets[0];
  const graphWallet = wallet?.chain === 'ethereum' && /^0x[a-f\d]{40}$/i.test(wallet.address);
  const risk = provider.risk && riskLevels[provider.risk];

  useEffect(() => {
    const controller = new AbortController();
    apiClient.getProviderDetails(provider.name, controller.signal)
      .then(data => { if (!controller.signal.aborted) setRecords(data); })
      .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [provider.name, attempt]);

  return (
    <>
      <div className={styles.providerSummary}>
        <span className="explorer-entity-icon"><Landmark size={17} aria-hidden="true" /></span>
        <div>
          <h3>{provider.name}</h3>
          <p>{provider.location ? locationLabel(provider.location) + (sample ? ' · Sample location' : '') : 'Location unavailable'}</p>
          {provider.location?.source && (
            <p>{provider.location.reference} · <a className="text-info hover:underline" href={provider.location.source} target="_blank" rel="noopener noreferrer">Location source <ArrowUpRight className="inline" size={12} aria-hidden="true" /></a></p>
          )}
        </div>
      </div>
      {view !== 'registry' && (
        <div className={styles.detailMetrics}>
          <div><span>{sample ? 'Sample transactions' : 'Linked transactions'}</span><strong>{provider.transactions.toLocaleString('en-US')}</strong></div>
          <div><span>{sample ? 'Sample volume' : 'Linked ETH volume'}</span><strong>{formatVolume(provider.volume, sample)}</strong></div>
        </div>
      )}
      {risk && (
        <div className={styles.riskNote}>
          <strong style={{ color: risk.color }}>{risk.label} sample risk</strong>
          <p>The map dataset gives this provider an example rating without supporting risk evidence.</p>
        </div>
      )}

      {failed ? (
        <div className={styles.detailSection} role="alert">
          <p>Could not load registry wallets or related cases.</p>
          <button type="button" className="btn-secondary" onClick={() => { setFailed(false); setAttempt(value => value + 1); }}>Retry</button>
        </div>
      ) : !records ? <p className={styles.detailSection} role="status">Loading registry and case records…</p> : (
        <>
          <section className={styles.detailSection} aria-labelledby="map-registry-title">
            <div className={styles.sectionHeading}>
              <h3 id="map-registry-title">Registry wallets</h3>
              <span className="chain mono">{records.wallet_count}</span>
            </div>
            <p>VASP address registry · Checked <time dateTime={records.checked_at}>{formatDataTime(records.checked_at)}</time></p>
            {records.last_verified && <p>Latest registry verification <time dateTime={records.last_verified}>{formatDataTime(records.last_verified)}</time></p>}
            {wallet ? (
              <div className={styles.walletCard}>
                {records.wallets.length > 1 && (
                  <select className="themed-select" aria-label="Registry wallet" value={wallet.id} onChange={event => setWalletId(event.target.value)}>
                    {records.wallets.map(item => (
                      <option key={item.id} value={item.id}>
                        {item.chain} · {item.address.slice(0, 8)}…{item.address.slice(-6)}{item.verified ? ' · verified' : ''}
                      </option>
                    ))}
                  </select>
                )}
                {records.wallet_count > records.wallets.length && <p>Showing {records.wallets.length} of {records.wallet_count} registry wallets.</p>}
                <code className={styles.address}>{wallet.address}</code>
                <div className={styles.walletMeta}>
                  <span>{wallet.chain}</span>
                  {wallet.address_type && <span>{wallet.address_type.replaceAll('_', ' ')}</span>}
                  <span style={{ color: wallet.verified ? 'var(--good)' : 'var(--warn)' }}>{wallet.verified ? 'Registry verified' : 'Unverified'}</span>
                </div>
                <p><RegistrySource source={wallet.source} /></p>
                {wallet.last_verified && <p>Address verified <time dateTime={wallet.last_verified}>{formatDataTime(wallet.last_verified)}</time></p>}
                {wallet.flags.length > 0 && (
                  <ul className={styles.flags} aria-label="Address risk records">
                    {wallet.flags.map(flag => (
                      <li key={flag.id}>
                        <strong><TriangleAlert size={13} aria-hidden="true" /> {flag.kind || 'Address risk flag'}{flag.label && ` · ${flag.label}`}</strong>
                        <p>Address-level record · {flag.source?.replaceAll('_', ' ') || 'Source unrecorded'}{flag.listed_at && <> · <time dateTime={flag.listed_at}>{formatDataTime(flag.listed_at)}</time></>}</p>
                      </li>
                    ))}
                  </ul>
                )}
                {graphWallet && (
                  <div className={styles.walletActions}>
                    <Link className="btn-secondary" href={`/graph?${new URLSearchParams({ wallet: wallet.address })}`}><Network size={14} aria-hidden="true" /> Open in Graph</Link>
                    <WatchWalletButton address={wallet.address} chain={wallet.chain} />
                  </div>
                )}
              </div>
            ) : <p>No wallets are registered under this provider name.</p>}
            {records.wallet_count > 0 && <Link className="text-xs text-info hover:underline" href={`/knowledge?${new URLSearchParams({ provider: provider.name })}`}>Browse all registry wallets <ArrowUpRight className="inline" size={12} aria-hidden="true" /></Link>}
          </section>

          <section className={styles.detailSection} aria-labelledby="map-cases-title">
            <div className={styles.sectionHeading}><h3 id="map-cases-title">Related cases</h3></div>
            <p>Cases whose saved analysis attributes a wallet to this provider.</p>
            {records.cases.length ? (
              <ul className={styles.caseLinks}>
                {records.cases.map(record => (
                  <li key={record.id}>
                    <Link href={`/cases/${record.id}`}>
                      <span><strong>{record.number}</strong><small>{record.title} · {caseLabels[record.status]}</small></span>
                      <ArrowUpRight size={14} aria-hidden="true" />
                    </Link>
                  </li>
                ))}
              </ul>
            ) : <p>No related cases found.</p>}
          </section>
        </>
      )}
    </>
  );
}
