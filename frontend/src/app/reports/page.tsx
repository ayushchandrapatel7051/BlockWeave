'use client';

import { useEffect, useState } from 'react';
import { FileText, FileSpreadsheet, FileJson, ArrowUpRight, Search } from 'lucide-react';
import Link from 'next/link';
import { DataSource, formatDataTime } from '@/components/layout/DataSource';
import { WorkspaceHeader, WorkspaceMetrics } from '@/components/layout/WorkspaceHeader';
import apiClient, { type CaseRecord } from '@/lib/api';

type Report = {
  id: string;
  title: string;
  type: 'investigation' | 'compliance' | 'monthly' | 'custom';
  createdAt: string;
  createdBy: string;
  cases: number;
  format: 'pdf' | 'csv' | 'json';
  size: string;
  status: 'ready' | 'generating' | 'failed';
};

export default function ReportsPage() {
  const [view, setView] = useState<'drafts' | 'examples'>('drafts');
  const [selectedType, setSelectedType] = useState<Report['type'] | 'all'>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [cases, setCases] = useState<CaseRecord[] | null>(null);
  const [checkedAt, setCheckedAt] = useState<string>();
  const [error, setError] = useState(false);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let active = true;
    setError(false);
    apiClient.listCases()
      .then(result => {
        if (!active) return;
        setCases([...result.cases].sort((a, b) => (b.updated_at ?? '').localeCompare(a.updated_at ?? '')));
        setCheckedAt(new Date().toISOString());
      })
      .catch(() => {
        if (active) setError(true);
      });
    return () => { active = false; };
  }, [refresh]);

  const reports: Report[] = [
    {
      id: '1',
      title: 'Monthly Investigation Summary - August 2026',
      type: 'monthly',
      createdAt: '2026-09-01',
      createdBy: 'K. Ito',
      cases: 127,
      format: 'pdf',
      size: '2.3 MB',
      status: 'ready',
    },
    {
      id: '2',
      title: 'High-Risk Wallet Attribution Report',
      type: 'investigation',
      createdAt: '2026-08-28',
      createdBy: 'M. Rossi',
      cases: 23,
      format: 'pdf',
      size: '1.8 MB',
      status: 'ready',
    },
    {
      id: '3',
      title: 'OFAC Compliance Report Q3 2026',
      type: 'compliance',
      createdAt: '2026-08-25',
      createdBy: 'S. Chen',
      cases: 45,
      format: 'pdf',
      size: '3.1 MB',
      status: 'ready',
    },
    {
      id: '4',
      title: 'Tornado.cash Mixer Analysis',
      type: 'investigation',
      createdAt: '2026-08-20',
      createdBy: 'A. Sharma',
      cases: 15,
      format: 'pdf',
      size: '1.2 MB',
      status: 'ready',
    },
    {
      id: '5',
      title: 'Transaction Data Export - All Cases',
      type: 'custom',
      createdAt: '2026-08-15',
      createdBy: 'K. Ito',
      cases: 127,
      format: 'csv',
      size: '856 KB',
      status: 'ready',
    },
  ];

  const filteredReports = reports.filter(report => {
    const matchesType = selectedType === 'all' || report.type === selectedType;
    const matchesSearch = report.title.toLowerCase().includes(searchQuery.toLowerCase()) ||
                         report.createdBy.toLowerCase().includes(searchQuery.toLowerCase());
    return matchesType && matchesSearch;
  });
  const query = searchQuery.trim().toLowerCase();
  const filteredCases = cases?.filter(record => [record.case_number, record.title, record.owner_name].some(value => value?.toLowerCase().includes(query))) ?? [];

  const getFormatIcon = (format: string) => {
    switch (format) {
      case 'pdf':
        return <FileText size={18} color="var(--crit)" />;
      case 'csv':
        return <FileSpreadsheet size={18} color="var(--good)" />;
      case 'json':
        return <FileJson size={18} color="var(--accent)" />;
      default:
        return <FileText size={18} color="var(--info)" />;
    }
  };

  const getTypeLabel = (type: string) => {
    switch (type) {
      case 'investigation': return { label: 'Investigation', color: 'var(--warn)' };
      case 'compliance': return { label: 'Compliance', color: 'var(--crit)' };
      case 'monthly': return { label: 'Monthly', color: 'var(--info)' };
      default: return { label: 'Custom', color: 'var(--ink-2)' };
    }
  };

  return (
    <main className="workspace-page custom-scrollbar">
      <div className="workspace-content">
        <WorkspaceHeader
          icon={FileText}
          title="Reports"
          description="Open report drafts generated from case evidence or browse report examples."
          actions={<Link href="/cases" className="btn-secondary">Go to Cases <ArrowUpRight size={14} /></Link>}
        />
        <div className="workspace-toolbar mb-4" role="group" aria-label="Report views">
          <button type="button" className={`mini-button ${view === 'drafts' ? 'active' : ''}`} aria-pressed={view === 'drafts'} onClick={() => { setView('drafts'); setSearchQuery(''); }}>Case drafts</button>
          <button type="button" className={`mini-button ${view === 'examples' ? 'active' : ''}`} aria-pressed={view === 'examples'} onClick={() => { setView('examples'); setSearchQuery(''); }}>Examples</button>
        </div>
        {view === 'drafts' ? (
          <>
            <DataSource source="Workspace cases" updatedAt={checkedAt} detail="Each draft is generated from its case notes and pinned transactions." />
            {error && <div role="alert" className="workspace-callout mb-4">Could not load case drafts.<button className="btn-secondary" onClick={() => setRefresh(value => value + 1)}>Retry</button></div>}
            <div className="workspace-toolbar mb-4">
              <div className="workspace-search">
                <Search size={16} aria-hidden="true" />
                <input className="themed-input" aria-label="Search case drafts" placeholder="Case number, title, or owner…" type="search" value={searchQuery} onChange={event => setSearchQuery(event.target.value)} />
              </div>
            </div>
            <section className="panel" aria-labelledby="drafts-title">
              <div className="panel-header"><h2 id="drafts-title" className="panel-title">Case drafts{cases && ` (${filteredCases.length})`}</h2></div>
              {filteredCases.length ? (
                <div className="workspace-table-scroll">
                  <table className="workspace-table text-left">
                    <thead><tr><th scope="col">Case</th><th scope="col">Status</th><th scope="col">Case updated</th><th scope="col">Report</th></tr></thead>
                    <tbody>
                      {filteredCases.map(record => (
                        <tr key={record.id}>
                          <td><div className="mono text-xs text-ink-1">{record.case_number}</div><div className="font-semibold">{record.title}</div></td>
                          <td className="capitalize">{record.status}</td>
                          <td className="mono whitespace-nowrap text-ink-1">{record.updated_at ? formatDataTime(record.updated_at) : '—'}</td>
                          <td><Link href={`/cases/${record.id}#report-draft`} className="mini-button whitespace-nowrap" aria-label={`Open report draft for ${record.case_number}`}>Open draft <ArrowUpRight size={14} /></Link></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="workspace-empty">
                  <FileText size={24} aria-hidden="true" />
                  <strong>{error ? 'Case drafts unavailable' : !cases ? 'Loading case drafts…' : cases.length ? 'No drafts match your search' : 'No case drafts yet'}</strong>
                  {cases?.length ? <button className="btn-secondary" onClick={() => setSearchQuery('')}>Clear search</button> : cases && <Link href="/cases" className="btn-secondary">Open Cases</Link>}
                </div>
              )}
            </section>
          </>
        ) : (
          <>
            <DataSource source="Sample reports" sample detail="Examples of report formats and coverage." />
            <WorkspaceMetrics metrics={[
              { label: 'Sample reports', value: reports.length },
              { label: 'Investigation reports', value: reports.filter(report => report.type === 'investigation').length },
              { label: 'Formats', value: new Set(reports.map(report => report.format)).size },
            ]} />
            <div className="workspace-toolbar mb-4">
              <div className="workspace-search">
                <Search size={16} aria-hidden="true" />
                <input
                  type="search"
                  aria-label="Search reports"
                  placeholder="Search by title or author…"
                  value={searchQuery}
                  onChange={event => setSearchQuery(event.target.value)}
                  className="themed-input"
                />
              </div>
              <select
                aria-label="Filter by report type"
                value={selectedType}
                onChange={event => setSelectedType(event.target.value as typeof selectedType)}
                className="themed-select"
              >
                <option value="all">All types</option>
                <option value="investigation">Investigation</option>
                <option value="compliance">Compliance</option>
                <option value="monthly">Monthly</option>
                <option value="custom">Custom</option>
              </select>
            </div>
            <section className="panel" aria-labelledby="reports-title">
              <div className="panel-header">
                <h2 id="reports-title" className="panel-title">Example report library ({filteredReports.length})</h2>
              </div>
              {filteredReports.length ? (
                <div className="workspace-table-scroll">
                  <table className="workspace-table text-left">
                    <thead className="text-xs">
                      <tr>
                        <th scope="col">Report</th>
                        <th scope="col">Type</th>
                        <th scope="col">Created (UTC)</th>
                        <th scope="col">Cases</th>
                        <th scope="col">Format</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredReports.map(report => {
                        const typeInfo = getTypeLabel(report.type);
                        return (
                          <tr key={report.id}>
                            <td>
                              <div className="flex min-w-52 items-center gap-3">
                                <span className="feed-icon">{getFormatIcon(report.format)}</span>
                                <div>
                                  <div className="font-semibold">{report.title}</div>
                                  <div className="mt-1 text-xs text-ink-2">{report.createdBy}</div>
                                </div>
                              </div>
                            </td>
                            <td>
                              <span className="status-chip" style={{
                                color: typeInfo.color,
                                background: `color-mix(in srgb, ${typeInfo.color} 12%, transparent)`,
                              }}>{typeInfo.label}</span>
                            </td>
                            <td className="mono whitespace-nowrap text-ink-1">{report.createdAt}</td>
                            <td className="mono text-ink-1">{report.cases}</td>
                            <td className="whitespace-nowrap">
                              <span className="chain mono uppercase">{report.format}</span>
                              <span className="ml-2 text-xs text-ink-2">{report.size}</span>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="workspace-empty">
                  <Search size={24} />
                  <strong>No reports match your filters</strong>
                  <button className="btn-secondary" onClick={() => {
                    setSearchQuery('');
                    setSelectedType('all');
                  }}>Clear filters</button>
                </div>
              )}
            </section>
          </>
        )}
      </div>
    </main>
  );
}
