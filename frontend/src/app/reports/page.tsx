'use client';

import { useState } from 'react';
import { FileText, Download, FileSpreadsheet, FileJson, Calendar, Filter, Plus, Search } from 'lucide-react';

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
  const [selectedType, setSelectedType] = useState<'all' | 'investigation' | 'compliance' | 'monthly'>('all');
  const [searchQuery, setSearchQuery] = useState('');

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
    <main className="workspace" style={{ gridColumn: '2', gridRow: '2', display: 'flex', flexDirection: 'column' }}>
      {/* Header */}
      <div style={{ padding: '24px 32px', borderBottom: '1px solid var(--line)' }}>
        <div style={{ marginBottom: '24px' }}>
          <h1 style={{ fontSize: '28px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '6px' }}>
            Reports & Documentation
          </h1>
          <p style={{ fontSize: '13px', color: 'var(--ink-3)' }}>
            Generate and manage investigation reports, compliance documents, and data exports
          </p>
        </div>

        {/* Search and Filters */}
        <div style={{ display: 'flex', gap: '12px', marginBottom: '24px' }}>
          <div style={{ flex: 1, position: 'relative' }}>
            <Search size={16} style={{ position: 'absolute', left: '12px', top: '50%', transform: 'translateY(-50%)', color: 'var(--ink-3)' }} />
            <input
              type="text"
              placeholder="Search reports..."
              value={searchQuery}
              onChange={e => setSearchQuery(e.target.value)}
              style={{
                width: '100%',
                height: '40px',
                paddingLeft: '40px',
                paddingRight: '16px',
                background: 'var(--bg-2)',
                border: '1px solid var(--line-strong)',
                borderRadius: '8px',
                color: 'var(--ink-0)',
                fontSize: '13px',
                outline: 'none',
                transition: 'border-color 0.15s',
              }}
              onFocus={(e) => e.target.style.borderColor = 'var(--accent)'}
              onBlur={(e) => e.target.style.borderColor = 'var(--line-strong)'}
            />
          </div>

          <select
            value={selectedType}
            onChange={e => setSelectedType(e.target.value as any)}
            style={{
              height: '40px',
              padding: '0 36px 0 16px',
              background: 'var(--bg-2)',
              border: '1px solid var(--line-strong)',
              borderRadius: '8px',
              color: 'var(--ink-0)',
              fontSize: '13px',
              cursor: 'pointer',
              appearance: 'none',
              backgroundImage: `url("data:image/svg+xml,%3Csvg width='10' height='6' viewBox='0 0 10 6' fill='none' xmlns='http://www.w3.org/2000/svg'%3E%3Cpath d='M1 1L5 5L9 1' stroke='%237a8794' stroke-width='1.5' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E")`,
              backgroundRepeat: 'no-repeat',
              backgroundPosition: 'right 16px center',
            }}
          >
            <option value="all">All Types</option>
            <option value="investigation">Investigation</option>
            <option value="compliance">Compliance</option>
            <option value="monthly">Monthly</option>
          </select>

          <button className="mini-button" style={{ height: '40px', padding: '0 16px' }}>
            <Filter size={14} /> More Filters
          </button>
        </div>

        {/* Quick Generate */}
        <div style={{
          padding: '20px',
          background: 'var(--bg-2)',
          border: '1px solid var(--line)',
          borderRadius: '12px',
        }}>
          <h3 style={{ fontSize: '13px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '16px' }}>
            Generate New Report
          </h3>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '12px' }}>
            <button style={{
              padding: '16px',
              background: 'var(--bg-1)',
              border: '1px solid var(--line-strong)',
              borderRadius: '8px',
              textAlign: 'left',
              cursor: 'pointer',
              transition: 'all 0.15s',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.borderColor = 'var(--accent)';
              e.currentTarget.style.background = 'var(--bg-3)';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.borderColor = 'var(--line-strong)';
              e.currentTarget.style.background = 'var(--bg-1)';
            }}>
              <div style={{
                width: '36px',
                height: '36px',
                borderRadius: '8px',
                background: 'rgba(245, 165, 36, 0.15)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                marginBottom: '12px',
              }}>
                <FileText size={18} color="var(--warn)" />
              </div>
              <div style={{ fontSize: '13px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '4px' }}>
                Investigation Report
              </div>
              <div style={{ fontSize: '11px', color: 'var(--ink-3)' }}>
                Detailed case analysis
              </div>
            </button>

            <button style={{
              padding: '16px',
              background: 'var(--bg-1)',
              border: '1px solid var(--line-strong)',
              borderRadius: '8px',
              textAlign: 'left',
              cursor: 'pointer',
              transition: 'all 0.15s',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.borderColor = 'var(--accent)';
              e.currentTarget.style.background = 'var(--bg-3)';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.borderColor = 'var(--line-strong)';
              e.currentTarget.style.background = 'var(--bg-1)';
            }}>
              <div style={{
                width: '36px',
                height: '36px',
                borderRadius: '8px',
                background: 'rgba(239, 76, 76, 0.15)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                marginBottom: '12px',
              }}>
                <FileText size={18} color="var(--crit)" />
              </div>
              <div style={{ fontSize: '13px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '4px' }}>
                Compliance Report
              </div>
              <div style={{ fontSize: '11px', color: 'var(--ink-3)' }}>
                Regulatory docs
              </div>
            </button>

            <button style={{
              padding: '16px',
              background: 'var(--bg-1)',
              border: '1px solid var(--line-strong)',
              borderRadius: '8px',
              textAlign: 'left',
              cursor: 'pointer',
              transition: 'all 0.15s',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.borderColor = 'var(--accent)';
              e.currentTarget.style.background = 'var(--bg-3)';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.borderColor = 'var(--line-strong)';
              e.currentTarget.style.background = 'var(--bg-1)';
            }}>
              <div style={{
                width: '36px',
                height: '36px',
                borderRadius: '8px',
                background: 'rgba(87, 199, 138, 0.15)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                marginBottom: '12px',
              }}>
                <FileSpreadsheet size={18} color="var(--good)" />
              </div>
              <div style={{ fontSize: '13px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '4px' }}>
                Data Export
              </div>
              <div style={{ fontSize: '11px', color: 'var(--ink-3)' }}>
                CSV/JSON export
              </div>
            </button>

            <button style={{
              padding: '16px',
              background: 'var(--bg-1)',
              border: '1px solid var(--line-strong)',
              borderRadius: '8px',
              textAlign: 'left',
              cursor: 'pointer',
              transition: 'all 0.15s',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.borderColor = 'var(--accent)';
              e.currentTarget.style.background = 'var(--bg-3)';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.borderColor = 'var(--line-strong)';
              e.currentTarget.style.background = 'var(--bg-1)';
            }}>
              <div style={{
                width: '36px',
                height: '36px',
                borderRadius: '8px',
                background: 'rgba(107, 163, 255, 0.15)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                marginBottom: '12px',
              }}>
                <Calendar size={18} color="var(--info)" />
              </div>
              <div style={{ fontSize: '13px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '4px' }}>
                Monthly Summary
              </div>
              <div style={{ fontSize: '11px', color: 'var(--ink-3)' }}>
                Periodic overview
              </div>
            </button>
          </div>
        </div>
      </div>

      {/* Reports List */}
      <div style={{ flex: 1, overflow: 'auto', padding: '24px 32px' }} className="custom-scrollbar">
        <div style={{ marginBottom: '16px', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <h3 style={{ fontSize: '15px', fontWeight: '600', color: 'var(--ink-0)' }}>
            Generated Reports ({filteredReports.length})
          </h3>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
          {filteredReports.map(report => {
            const typeInfo = getTypeLabel(report.type);
            return (
              <div
                key={report.id}
                style={{
                  padding: '20px',
                  background: 'var(--bg-1)',
                  border: '1px solid var(--line)',
                  borderRadius: '12px',
                  cursor: 'pointer',
                  transition: 'all 0.15s',
                }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.borderColor = 'var(--accent)';
                  e.currentTarget.style.background = 'var(--bg-2)';
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.borderColor = 'var(--line)';
                  e.currentTarget.style.background = 'var(--bg-1)';
                }}
              >
                <div style={{ display: 'flex', alignItems: 'start', gap: '16px' }}>
                  {/* Icon */}
                  <div style={{
                    width: '48px',
                    height: '48px',
                    borderRadius: '10px',
                    background: 'var(--bg-3)',
                    border: '1px solid var(--line-strong)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    flexShrink: 0,
                  }}>
                    {getFormatIcon(report.format)}
                  </div>

                  {/* Details */}
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <h4 style={{ fontSize: '15px', fontWeight: '600', color: 'var(--ink-0)', marginBottom: '8px' }}>
                      {report.title}
                    </h4>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap', fontSize: '12px' }}>
                      <span style={{
                        padding: '4px 10px',
                        borderRadius: '6px',
                        background: `${typeInfo.color}20`,
                        color: typeInfo.color,
                        fontWeight: '600',
                        fontSize: '11px',
                        textTransform: 'uppercase',
                        letterSpacing: '0.05em',
                      }}>
                        {typeInfo.label}
                      </span>
                      <span style={{ color: 'var(--ink-3)' }}>
                        Created by {report.createdBy}
                      </span>
                      <span style={{ color: 'var(--ink-3)', whiteSpace: 'nowrap' }}>
                        {report.createdAt} UTC
                      </span>
                      <span style={{ color: 'var(--ink-3)' }}>
                        {report.cases} cases
                      </span>
                      <span className="mono" style={{ color: 'var(--ink-3)' }}>
                        {report.size}
                      </span>
                      <span className="mono" style={{
                        padding: '4px 8px',
                        borderRadius: '4px',
                        background: 'var(--bg-3)',
                        color: 'var(--ink-2)',
                        fontSize: '10px',
                        fontWeight: '600',
                        textTransform: 'uppercase',
                      }}>
                        {report.format}
                      </span>
                    </div>
                  </div>

                  {/* Download Button */}
                  <button style={{
                    padding: '10px 18px',
                    background: 'var(--accent)',
                    border: 'none',
                    borderRadius: '8px',
                    color: 'var(--bg-0)',
                    fontSize: '13px',
                    fontWeight: '600',
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '8px',
                    transition: 'all 0.15s',
                    flexShrink: 0,
                  }}
                  onMouseEnter={(e) => {
                    e.currentTarget.style.background = '#ffb63d';
                    e.currentTarget.style.transform = 'translateY(-1px)';
                  }}
                  onMouseLeave={(e) => {
                    e.currentTarget.style.background = 'var(--accent)';
                    e.currentTarget.style.transform = 'translateY(0)';
                  }}>
                    <Download size={14} />
                    Download
                  </button>
                </div>
              </div>
            );
          })}
        </div>

        {filteredReports.length === 0 && (
          <div style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            height: '300px',
            color: 'var(--ink-3)',
          }}>
            <FileText size={48} style={{ marginBottom: '16px', opacity: 0.5 }} />
            <div style={{ fontSize: '15px', fontWeight: '500', marginBottom: '8px' }}>
              No reports found
            </div>
            <div style={{ fontSize: '13px' }}>
              Try adjusting your search or filters
            </div>
          </div>
        )}
      </div>
    </main>
  );
}
