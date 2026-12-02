'use client';

import { ChevronRight, Search } from 'lucide-react';
import type { ReactNode } from 'react';
import { formatVolume, riskLevels, summarize, type MapProvider, type MapView, type Measure } from './map-data';
import { locationLabel } from './provider-geography';
import styles from './page.module.css';

const byName = (a: string, b: string) => a.localeCompare(b);

export function ProviderList({ entries, onSelect }: { entries: MapProvider[]; onSelect: (provider: MapProvider) => void }) {
  return (
    <ul className="explorer-list">
      {entries.map(entry => (
        <li key={entry.key}>
          <button type="button" className="explorer-row" onClick={() => onSelect(entry)}>
            <span className="explorer-dot" style={{ background: entry.risk ? riskLevels[entry.risk].color : 'var(--info)' }} />
            <span className="min-w-0 flex-1">
              <strong className="block truncate">{entry.name}</strong>
              <small>{entry.location ? locationLabel(entry.location) : 'Location unavailable'}</small>
            </span>
            {entry.risk && <span className="text-xs" style={{ color: riskLevels[entry.risk].color }}>{riskLevels[entry.risk].label}</span>}
            <ChevronRight size={15} aria-hidden="true" className="text-ink-2" />
          </button>
        </li>
      ))}
    </ul>
  );
}

export default function LocationDirectory({
  entries, view, onProvider, onCountry, query, setQuery, riskFilter, setRiskFilter, measure, setMeasure, resetFilters,
}: {
  entries: MapProvider[];
  view: MapView;
  onProvider: (provider: MapProvider) => void;
  onCountry: (country: string) => void;
  query: string;
  setQuery: (query: string) => void;
  riskFilter: string;
  setRiskFilter: (risk: string) => void;
  measure: Measure;
  setMeasure: (measure: Measure) => void;
  resetFilters: () => void;
}) {
  const sample = view === 'sample';
  const registry = view === 'registry';
  const grouped = new Map<string, MapProvider[]>();
  const unmapped: MapProvider[] = [];
  for (const entry of entries) {
    if (!entry.location) {
      unmapped.push(entry);
      continue;
    }
    const { country } = entry.location;
    const group = grouped.get(country) ?? [];
    group.push(entry);
    grouped.set(country, group);
  }

  const jurisdictions = Array.from(grouped, ([name, providers]) => ({
    name,
    providers,
    risk: Math.max(0, ...providers.map(provider => provider.risk ? riskLevels[provider.risk].rank : 0)),
    highRisk: providers.filter(provider => provider.risk && riskLevels[provider.risk].rank >= 3).length,
    ...summarize(providers, sample),
  }));

  jurisdictions.sort((a, b) => {
    if (measure === 'risk') return b.risk - a.risk || b.highRisk - a.highRisk || b.volume - a.volume || byName(a.name, b.name);
    if (measure === 'providers') return b.providers.length - a.providers.length || byName(a.name, b.name);
    return b.volume - a.volume || byName(a.name, b.name);
  });

  const mappedVolume = jurisdictions.reduce((sum, jurisdiction) => sum + jurisdiction.volume, 0);
  const byProvider = entries.slice().sort((a, b) => byName(a.name, b.name));
  const locationSearch = Boolean(query.trim());

  return (
    <>
      <div className="workspace-search">
        <Search size={14} aria-hidden="true" />
        <input type="search" className="themed-input" aria-label="Find a provider or jurisdiction" placeholder="Provider, city, or jurisdiction…" value={query} onChange={event => setQuery(event.target.value)} />
      </div>
      <div className={styles.directoryFilters}>
        {sample && (
          <select className="themed-select" aria-label="Filter by sample risk" value={riskFilter} onChange={event => setRiskFilter(event.target.value)}>
            <option value="all">All risk levels</option><option value="high">High / critical</option><option value="medium">Medium</option><option value="low">Low</option>
          </select>
        )}
        {!registry && !locationSearch && (
          <select className="themed-select" aria-label="Rank jurisdictions by" value={measure} onChange={event => setMeasure(event.target.value as Measure)}>
            {sample && <option value="risk">Rank by risk</option>}
            <option value="volume">Rank by volume</option>
            <option value="providers">Rank by providers</option>
          </select>
        )}
      </div>
      {entries.length === 0 ? (
        <div className={styles.directoryEmpty}>
          <strong>{query.trim() || riskFilter !== 'all' ? 'No providers match' : registry ? 'The provider registry is empty' : 'No providers in this trace'}</strong>
          {(query.trim() || riskFilter !== 'all') && <button className="btn-secondary" onClick={resetFilters}>Clear filters</button>}
        </div>
      ) : locationSearch ? (
        <ProviderList entries={byProvider} onSelect={onProvider} />
      ) : (
        <>
          {jurisdictions.length > 0 && (
            <ul className={styles.jurisdictions} aria-label="Ranked jurisdictions">
              {jurisdictions.map(jurisdiction => {
                const share = mappedVolume > 0 ? jurisdiction.volume / mappedVolume * 100 : 0;
                return (
                  <li key={jurisdiction.name}>
                    <button type="button" className={styles.jurisdiction} onClick={() => onCountry(jurisdiction.name)}>
                      <span className={styles.jurisdictionTop}>
                        <strong>{jurisdiction.name}</strong>
                        {!registry && <span className="mono">{formatVolume(jurisdiction.volume, sample)}</span>}
                        <ChevronRight size={15} aria-hidden="true" />
                      </span>
                      <span className={styles.jurisdictionMeta}>
                        <small>{jurisdiction.providers.length} {jurisdiction.providers.length === 1 ? 'provider' : 'providers'}</small>
                        {jurisdiction.highRisk > 0 && <small className={styles.highRisk}>{jurisdiction.highRisk} high / critical</small>}
                        {mappedVolume > 0 && <small className="ml-auto">{share.toLocaleString('en-US', { maximumFractionDigits: 1 })}% of mapped volume</small>}
                      </span>
                      {mappedVolume > 0 && <span className={styles.shareTrack} aria-hidden="true"><i style={{ width: `${share}%` }} /></span>}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
          {unmapped.length > 0 && <><h3 className="explorer-subtitle">Unmapped providers <span>{unmapped.length}</span></h3><ProviderList entries={unmapped} onSelect={onProvider} /></>}
        </>
      )}
    </>
  );
}

export function GroupDetails({ title, entries, view, totalVolume, onSelect }: {
  title: string; entries: MapProvider[]; view: MapView; totalVolume: number; onSelect: (provider: MapProvider) => void;
}) {
  const sample = view === 'sample';
  const { volume, transactions } = summarize(entries, sample);
  const share = totalVolume > 0 ? volume / totalVolume * 100 : null;
  const highRisk = entries.filter(entry => entry.risk && riskLevels[entry.risk].rank >= 3).length;
  const facts: [string, ReactNode][] = [['Providers', entries.length]];
  if (view === 'registry') {
    const wallets = entries.reduce((total, entry) => total + (entry.coverage?.wallets ?? 0), 0);
    facts.push(['Registry wallets', wallets.toLocaleString('en-US')]);
  } else {
    facts.push(
      [sample ? 'Sample transactions' : 'Linked transactions', transactions.toLocaleString('en-US')],
      [sample ? 'Sample volume' : 'Linked ETH volume', formatVolume(volume, sample)],
    );
  }
  if (sample) facts.push(['High / critical sample risk', highRisk]);
  if (share !== null) facts.push(['Share of mapped volume', share.toLocaleString('en-US', { maximumFractionDigits: 1 }) + '%']);

  return (
    <>
      <div className={styles.groupDetails}>
        <h3>{title}</h3>
        <dl className="explorer-facts">
          {facts.map(([label, value]) => <div key={label}><dt>{label}</dt><dd className="mono">{value}</dd></div>)}
        </dl>
      </div>
      <h3 className="explorer-subtitle">Providers <span>{entries.length}</span></h3>
      <ProviderList entries={entries} onSelect={onSelect} />
    </>
  );
}
