'use client';
import { useState } from 'react';
import { Briefcase, CircleCheck, Copy, ExternalLink, ShieldAlert, WalletCards, Building2 } from 'lucide-react';
import type { GraphNode } from '@/components/graph/GraphCanvas';

interface Analysis {
  wallet_address: string;
  chain: string;
  wallet_info?: { address?: string; balance?: number; tx_count?: number; first_seen?: string; last_active?: string };
  attribution?: {
    vasp_name: string; vasp_type: string; confidence_score: number;
    confidence_level: string; hops: number; path: string[];
    deposit_address: string; total_value_traced: number;
  } | null;
  risk_assessment?: {
    risk_score: number; risk_level: string;
    risk_factors?: Array<{ type?: string; score?: number; severity?: string; description?: string }>;
  } | null;
}

interface Props {
  selectedNode?: GraphNode | null;
  analysis?: Analysis | null;
  phase?: string;
  vaspFound?: boolean;
  onCreateCase?: () => void;
  caseSaved?: boolean;
}

const trunc = (addr: string) => (addr.length > 14 ? `${addr.slice(0, 8)}...${addr.slice(-6)}` : addr);

export default function RightPanel({ selectedNode, analysis, phase = 'ready', vaspFound, onCreateCase, caseSaved }: Props) {
  const [tab, setTab] = useState('overview');
  const [copied, setCopied] = useState(false);

  const data = selectedNode?.data;
  const attr = analysis?.attribution ?? null;
  const risk = analysis?.risk_assessment?.risk_score ?? data?.risk ?? 0;
  const riskColor = risk >= 80 ? 'var(--crit)' : risk >= 60 ? 'var(--warn)' : risk >= 40 ? 'var(--info)' : 'var(--good)';
  const factors = analysis?.risk_assessment?.risk_factors ?? [];

  const copyAddress = async (address: string) => {
    try { await navigator.clipboard.writeText(address); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* clipboard unavailable */ }
  };

  return (
    <div className="panel" style={{ height: '100%', border: 0 }}>
      <div className="panel-header" style={{ padding: 0 }}>
        <button className={`mini-button ${tab === 'overview' ? 'active' : ''}`} style={{ flex: 1, height: 38, border: 0, borderRadius: 0 }} onClick={() => setTab('overview')}>Overview</button>
        <button className={`mini-button ${tab === 'trace' ? 'active' : ''}`} style={{ flex: 1, height: 38, border: 0, borderRadius: 0 }} onClick={() => setTab('trace')}>Trace</button>
        <button className={`mini-button ${tab === 'risk' ? 'active' : ''}`} style={{ flex: 1, height: 38, border: 0, borderRadius: 0 }} onClick={() => setTab('risk')}>Risk</button>
      </div>
      <div className="panel-body custom-scrollbar section-pad">
        {tab === 'overview' && (
          <>
            {selectedNode ? (
              <div className="panel" style={{ padding: 12, border: '1px solid var(--line-strong)', borderRadius: 5, marginBottom: 18 }}>
                <div className="panel-title" style={{ marginBottom: 8 }}><WalletCards size={14} color="var(--accent)"/> Selected entity · {data?.type}</div>
                <div className="mono" style={{ color: 'var(--ink-1)', fontSize: 10, overflowWrap: 'anywhere', margin: '6px 0' }}>{data?.address || '—'}</div>
                {data?.confidence !== undefined && <div style={{ color: 'var(--good)', fontSize: 11, marginBottom: 6 }}>Attribution confidence {data.confidence}%</div>}
                <div style={{ display: 'flex', gap: 6 }}>
                  <button className="mini-button" onClick={() => data?.address && copyAddress(data.address)}><Copy size={11}/> {copied ? 'Copied' : 'Copy'}</button>
                  <a className="mini-button" style={{ textDecoration: 'none' }} href={data?.address && analysis?.chain ? `https://etherscan.io/address/${data.address}` : '#'} target="_blank" rel="noreferrer"><ExternalLink size={11}/> Explorer</a>
                </div>
              </div>
            ) : (
              <div className="empty-state" style={{ minHeight: 80 }}><WalletCards size={20} color="var(--ink-3)"/><span>Click a node to inspect it</span></div>
            )}

            <div className="panel-title" style={{ margin: '4px 0 10px' }}><Building2 size={14} color="var(--info)"/> Nearest VASP</div>
            <div className="panel" style={{ padding: 12, border: '1px solid var(--line-strong)', borderRadius: 5 }}>
              {phase !== 'ready' ? <span style={{ color: 'var(--ink-3)' }}>Waiting for analysis...</span>
                : attr ? (
                  <>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
                      <strong style={{ color: 'var(--ink-0)', fontSize: 15 }}>{attr.vasp_name}</strong>
                      <span className="mono" style={{ color: 'var(--good)', fontSize: 12 }}>{Math.round(attr.confidence_score)}%</span>
                    </div>
                    <div className="mono" style={{ margin: '8px 0', fontSize: 10, color: 'var(--ink-2)' }}>
                      {attr.vasp_type} · {attr.hops} hop{attr.hops === 1 ? '' : 's'} · {attr.confidence_level.replace('_', ' ')}
                    </div>
                    <div className="mono" style={{ display: 'grid', gap: 8, color: 'var(--ink-2)', fontSize: 10 }}>
                      <span>DEPOSIT<br /><b style={{ color: 'var(--ink-0)' }}>{trunc(attr.deposit_address)}</b></span>
                      <span>VALUE TRACED<br /><b style={{ color: 'var(--ink-0)' }}>{attr.total_value_traced} {analysis?.chain === 'bitcoin' ? 'BTC' : 'ETH'}</b></span>
                      <span>BALANCE<br /><b style={{ color: 'var(--ink-0)' }}>{analysis?.wallet_info?.balance ?? '—'}</b></span>
                    </div>
                  </>
                ) : (
                  <div>
                    <span style={{ color: 'var(--warn)', display: 'block', marginBottom: 8 }}>No VASP path found for this wallet.</span>
                    <div style={{ fontSize: 10, color: 'var(--ink-3)', lineHeight: 1.5 }}>
                      This can happen if:<br/>
                      • The wallet hasn't transacted with known exchanges<br/>
                      • The trace depth limit was reached<br/>
                      • The wallet uses privacy tools<br/><br/>
                      Try re-running the analysis or use a wallet with known exchange activity.
                    </div>
                  </div>
                )}
            </div>

            {onCreateCase && phase === 'ready' && (
              <button
                type="button"
                onClick={onCreateCase}
                title="Save this investigation as a case"
                style={{
                  marginTop: 12,
                  width: '100%',
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: 7,
                  minHeight: 74,
                  padding: '14px 12px',
                  background: caseSaved ? 'rgba(87, 199, 138, .07)' : 'var(--bg-2)',
                  border: `1px solid ${caseSaved ? 'rgba(87, 199, 138, .45)' : 'var(--line-strong)'}`,
                  borderRadius: 5,
                  color: caseSaved ? 'var(--good)' : 'var(--ink-1)',
                  cursor: 'pointer',
                  transition: 'border-color .15s, color .15s, background .15s',
                }}
              >
                {caseSaved ? <CircleCheck size={18} /> : <Briefcase size={18} />}
                <span
                  style={{
                    fontSize: 10,
                    fontWeight: 700,
                    letterSpacing: '.08em',
                    textTransform: 'uppercase',
                  }}
                >
                  {caseSaved ? 'Saved as case' : 'Create Case'}
                </span>
                {!caseSaved && (
                  <span style={{ fontSize: 9, color: 'var(--ink-3)', letterSpacing: 0, textTransform: 'none' }}>
                    Save wallet, graph &amp; risk data
                  </span>
                )}
              </button>
            )}
          </>
        )}

        {tab === 'trace' && (
          <>
            <div className="panel-title" style={{ marginBottom: 10 }}>Transaction path</div>
            {attr?.path?.length ? (
              <div>
                {attr.path.map((address, i) => (
                  <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '8px 0' }}>
                    <span className="mono" style={{ width: 18, color: 'var(--ink-3)', fontSize: 10 }}>{i}</span>
                    <span className="mono" style={{ flex: 1, fontSize: 10, color: i === 0 ? 'var(--accent)' : i === attr.path.length - 1 ? 'var(--good)' : 'var(--ink-1)', overflowWrap: 'anywhere' }}>{address}</span>
                  </div>
                ))}
                <div style={{ marginTop: 10, padding: 8, border: '1px solid var(--line-strong)', borderRadius: 4, fontSize: 10, color: 'var(--ink-3)' }} className="mono">
                  {attr.hops} HOP{attr.hops === 1 ? '' : 'S'} · {attr.total_value_traced} TRACED
                </div>
              </div>
            ) : <div className="empty-state" style={{ minHeight: 80 }}>No path available.</div>}
          </>
        )}

        {tab === 'risk' && (
          <>
            <div className="panel-title" style={{ marginBottom: 10 }}><ShieldAlert size={14} color="var(--crit)"/> Risk assessment</div>
            <div className="panel" style={{ padding: 12, border: '1px solid var(--line-strong)', borderRadius: 5 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 10 }}>
                <span style={{ color: 'var(--ink-2)' }}>Risk score</span>
                <strong style={{ color: riskColor, fontSize: 22 }}>{risk}<small style={{ color: 'var(--ink-3)', fontSize: 11 }}>/100</small></strong>
              </div>
              <div style={{ height: 4, background: 'var(--bg-3)', marginBottom: 12 }}>
                <div style={{ width: `${risk}%`, height: '100%', background: riskColor }}/>
              </div>
              <div className="mono" style={{ fontSize: 10, color: 'var(--ink-2)', textTransform: 'uppercase' }}>{analysis?.risk_assessment?.risk_level ?? 'unknown'} risk</div>
              {factors.length > 0 && (
                <div style={{ marginTop: 12 }}>
                  {factors.map((factor, i) => (
                    <div key={i} style={{ padding: '7px 8px', margin: '6px 0', background: 'var(--bg-2)', borderRadius: 4, fontSize: 10 }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                        <b style={{ color: 'var(--ink-1)', textTransform: 'capitalize' }}>{(factor.type ?? 'factor').replace(/_/g, ' ')}</b>
                        <span style={{ color: 'var(--crit)' }}>+{factor.score ?? 0}</span>
                      </div>
                      {factor.description && <div style={{ color: 'var(--ink-3)', marginTop: 3 }}>{factor.description}</div>}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
