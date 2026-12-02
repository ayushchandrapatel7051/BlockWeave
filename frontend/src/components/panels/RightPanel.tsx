'use client';
import { useState, type ReactNode } from 'react';
import { Briefcase, CircleCheck, Copy, Cpu, ExternalLink, ShieldAlert, WalletCards, Building2 } from 'lucide-react';
import type { GraphNode } from '@/components/graph/GraphCanvas';
import type { WalletMLIntelligence } from '@/lib/api';
import { formatVaspEntity } from '@/lib/entityLabels';

interface Analysis {
  wallet_address: string;
  chain: string;
  wallet_info?: { address?: string; balance?: number; tx_count?: number; first_seen?: string; last_active?: string };
  attribution?: {
    vasp_name: string; vasp_type: string; confidence_score: number;
    confidence_level: string; hops: number; path: string[];
    vasp_address?: string; deposit_address: string; direction?: string;
    total_value_traced: number;
  } | null;
  risk_assessment?: {
    risk_score: number; risk_level: string;
    risk_factors?: Array<{ type?: string; label?: string; score?: number; severity?: string; description?: string }>;
    ml_anomaly_score?: number | null;
    supervised_risk_probability?: number | null;
    supervised_model_available?: boolean;
    supervised_probability_reliable?: boolean;
    ml_in_training_set?: boolean;
    known_risk_match?: boolean;
    known_risk_evidence?: {
      matched?: boolean;
      entity_name?: string | null;
      sanction_type?: string | null;
      description?: string | null;
      source?: string | null;
    } | null;
    evidence_quality?: string | null;
    data_completeness?: number | null;
    behavioral_attributions?: Array<{
      feature: string; value?: number; contribution: number;
      direction?: 'increases_risk' | 'decreases_risk';
    }>;
    graph_features?: {
      risky_neighbor_count?: number | null;
      min_hop_to_risky_address?: number | null;
      two_hop_unique_addresses?: number | null;
    } | null;
    score_breakdown?: Record<string, unknown>;
  } | null;
  ml_intelligence?: WalletMLIntelligence | null;
}

interface Props {
  selectedNode?: GraphNode | null;
  analysis?: Analysis | null;
  phase?: string;
  vaspFound?: boolean;
  onCreateCase?: () => void;
  caseSaved?: boolean;
  attributionOutsideWindow?: boolean;
  attributionDate?: string | null;
  timeframeLabel?: string;
  entityPicker?: ReactNode;
  overviewActions?: ReactNode;
  transfers?: ReactNode;
}

const trunc = (addr: string) => (addr.length > 14 ? `${addr.slice(0, 8)}...${addr.slice(-6)}` : addr);

export default function RightPanel({
  selectedNode,
  analysis,
  phase = 'ready',
  vaspFound,
  onCreateCase,
  caseSaved,
  attributionOutsideWindow = false,
  attributionDate = null,
  timeframeLabel,
  entityPicker,
  overviewActions,
  transfers,
}: Props) {
  const [tab, setTab] = useState('overview');
  const [copied, setCopied] = useState(false);

  const data = selectedNode?.data;
  const attr = analysis?.attribution ?? null;
  const vaspEntity = attr
    ? formatVaspEntity({
        vaspName: attr.vasp_name,
        vaspType: attr.vasp_type,
        address: attr.vasp_address || attr.deposit_address,
      })
    : null;
  const risk = analysis?.risk_assessment?.risk_score ?? data?.risk ?? 0;
  const riskColor = risk >= 80 ? 'var(--crit)' : risk >= 60 ? 'var(--warn)' : risk >= 40 ? 'var(--info)' : 'var(--good)';
  const factors = analysis?.risk_assessment?.risk_factors ?? [];
  const attributions = analysis?.risk_assessment?.behavioral_attributions ?? [];
  const supervised = analysis?.risk_assessment?.supervised_risk_probability ?? null;
  const supervisedAvailable = analysis?.risk_assessment?.supervised_model_available ?? false;
  const anomaly = analysis?.risk_assessment?.ml_anomaly_score ?? null;
  const evidenceQuality = analysis?.risk_assessment?.evidence_quality ?? null;
  const completeness = analysis?.risk_assessment?.data_completeness ?? null;
  const mlInTrainingSet = Boolean(
    analysis?.risk_assessment?.ml_in_training_set
    || analysis?.risk_assessment?.score_breakdown?.ml_in_training_set
  );
  const hasModelSignal = supervisedAvailable || anomaly !== null;
  const chainUnit = analysis?.chain === 'bitcoin' ? 'BTC' : 'ETH';
  const breakdown = analysis?.risk_assessment?.score_breakdown as
    | { clipped?: boolean; raw_factor_sum?: number; fused_score?: number; deterministic_score?: number }
    | undefined;
  const computedFactorSum = factors.reduce((acc, f) => acc + (typeof f.score === 'number' ? f.score : 0), 0);
  const rawScoreTotal = typeof breakdown?.raw_factor_sum === 'number'
    ? breakdown.raw_factor_sum
    : typeof breakdown?.fused_score === 'number' && breakdown.fused_score > computedFactorSum
      ? breakdown.fused_score
      : computedFactorSum;
  const isScoreCapped = Boolean(breakdown?.clipped) || rawScoreTotal > risk;
  const targetAddrLower = (analysis?.wallet_address || '').toLowerCase();
  const vaspAddrLower = (attr?.vasp_address || attr?.deposit_address || '').toLowerCase();
  const selectedIsTarget = Boolean(
    data?.address && targetAddrLower && data.address.toLowerCase() === targetAddrLower
  ) || data?.type === 'suspect';
  const selectedIsConfirmedThreat = Boolean(
    data?.isSanctioned || (selectedIsTarget && analysis?.risk_assessment?.known_risk_match)
  );
  const selectedRoleLabel = selectedIsConfirmedThreat
    ? 'SANCTIONED / CONFIRMED THREAT'
    : (data?.type || 'entity');

  const copyAddress = async (address: string) => {
    try { await navigator.clipboard.writeText(address); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* clipboard unavailable */ }
  };

  return (
    <div className="panel" style={{ height: '100%', border: 0 }}>
      <div className="panel-header" style={{ padding: 0 }}>
        <button aria-pressed={tab === 'overview'} className={`mini-button ${tab === 'overview' ? 'active' : ''}`} style={{ flex: 1, height: 38, border: 0, borderRadius: 0 }} onClick={() => setTab('overview')}>Overview</button>
        <button aria-pressed={tab === 'trace'} className={`mini-button ${tab === 'trace' ? 'active' : ''}`} style={{ flex: 1, height: 38, border: 0, borderRadius: 0 }} onClick={() => setTab('trace')}>Trace</button>
        {transfers && <button aria-pressed={tab === 'transfers'} className={`mini-button ${tab === 'transfers' ? 'active' : ''}`} style={{ flex: 1, height: 38, border: 0, borderRadius: 0 }} onClick={() => setTab('transfers')}>Transfers</button>}
        <button aria-pressed={tab === 'risk'} className={`mini-button ${tab === 'risk' ? 'active' : ''}`} style={{ flex: 1, height: 38, border: 0, borderRadius: 0 }} onClick={() => setTab('risk')}>Risk</button>
      </div>
      <div className="panel-body custom-scrollbar section-pad">
        {tab === 'overview' && (
          <>
            {entityPicker}
            {selectedNode ? (
              <div className="panel" style={{ padding: 12, border: `1px solid ${selectedIsConfirmedThreat ? 'rgba(239, 76, 76, 0.5)' : 'var(--line-strong)'}`, borderRadius: 5, marginBottom: 18 }}>
                <div className="panel-title" style={{ marginBottom: 8, color: selectedIsConfirmedThreat ? 'var(--crit)' : undefined }}>
                  <WalletCards size={14} color={selectedIsConfirmedThreat ? 'var(--crit)' : 'var(--accent)'}/> Selected entity · {selectedRoleLabel}
                </div>
                <div className="mono" style={{ color: 'var(--ink-1)', fontSize: 10, overflowWrap: 'anywhere', margin: '6px 0' }}>{data?.address || '—'}</div>
                {data?.balance !== undefined && (
                  <div className="mono" style={{ color: 'var(--ink-2)', fontSize: 10, marginBottom: 6 }}>
                    Balance: <b style={{ color: 'var(--ink-0)' }}>{Number(data.balance).toFixed(4)} {chainUnit}</b>
                  </div>
                )}
                {data?.confidence !== undefined && <div style={{ color: 'var(--good)', fontSize: 11, marginBottom: 6 }}>Attribution confidence {data.confidence}%</div>}
                <div style={{ display: 'flex', gap: 6 }}>
                  <button className="mini-button" onClick={() => data?.address && copyAddress(data.address)}><Copy size={11}/> {copied ? 'Copied' : 'Copy'}</button>
                  <a className="mini-button" style={{ textDecoration: 'none' }} href={data?.address && analysis?.chain ? `https://etherscan.io/address/${data.address}` : '#'} target="_blank" rel="noreferrer"><ExternalLink size={11}/> Explorer</a>
                </div>
              </div>
            ) : (
              <div className="empty-state" style={{ minHeight: 80 }}><WalletCards size={20} color="var(--ink-3)"/><span>Click a node to inspect it</span></div>
            )}

            {overviewActions}
            <div className="panel-title" style={{ margin: '4px 0 10px' }}><Building2 size={14} color="var(--info)"/> Nearest VASP</div>
            <div className="panel" style={{ padding: 12, border: '1px solid var(--line-strong)', borderRadius: 5 }}>
              {phase !== 'ready' ? <span style={{ color: 'var(--ink-3)' }}>Waiting for analysis...</span>
                : attr && vaspEntity ? (
                  <>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
                      <strong style={{ color: 'var(--ink-0)', fontSize: 15 }}>{vaspEntity.title}</strong>
                      <span className="mono" style={{ color: 'var(--good)', fontSize: 12 }}>{Math.round(attr.confidence_score)}%</span>
                    </div>
                    <div className="mono" style={{ marginTop: 2, fontSize: 10, color: 'var(--ink-2)' }}>
                      {vaspEntity.subtitle}
                    </div>
                    <div style={{ marginTop: 5, fontSize: 10, color: 'var(--ink-3)', lineHeight: 1.4 }}>
                      Confidence in source identification and path — not proof of ownership.
                    </div>
                    <div className="mono" style={{ margin: '8px 0', fontSize: 10, color: 'var(--ink-2)' }}>
                      {attr.vasp_type} · {attr.hops} hop{attr.hops === 1 ? '' : 's'} · {attr.confidence_level.replace('_', ' ')} confidence
                    </div>
                    <div className="mono" style={{ display: 'grid', gap: 8, color: 'var(--ink-2)', fontSize: 10 }}>
                      <span>
                        {attr.direction === 'incoming' ? 'FUNDING SOURCE (exchange withdrawal)' : 'DEPOSIT'}
                        <br />
                        <b style={{ color: 'var(--ink-0)' }}>{trunc(attr.vasp_address || attr.deposit_address)}</b>
                      </span>
                      <span>VALUE TRACED<br /><b style={{ color: 'var(--ink-0)' }}>{attr.total_value_traced} {chainUnit}</b></span>
                    </div>
                    {attr.direction === 'incoming' && (
                      <div
                        style={{
                          marginTop: 10,
                          padding: '6px 8px',
                          borderRadius: 4,
                          fontSize: 10,
                          color: 'var(--ink-2)',
                          background: 'rgba(91, 141, 239, 0.08)',
                          border: '1px solid rgba(91, 141, 239, 0.28)',
                          lineHeight: 1.4,
                        }}
                      >
                        KYC lead: the {vaspEntity.organization} account that requested this withdrawal.
                      </div>
                    )}
                    {attributionOutsideWindow && (
                      <div
                        className="mono"
                        style={{
                          marginTop: 10,
                          padding: '6px 8px',
                          borderRadius: 4,
                          fontSize: 10,
                          color: 'var(--warn)',
                          background: 'rgba(245, 165, 36, 0.08)',
                          border: '1px dashed rgba(245, 165, 36, 0.45)',
                        }}
                      >
                        Outside selected {timeframeLabel || 'time'} window
                        {attributionDate ? ` (${attributionDate} UTC)` : ''} — shown dashed on graph.
                      </div>
                    )}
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

        {tab === 'transfers' && transfers}

        {tab === 'trace' && (
          <>
            <div className="panel-title" style={{ marginBottom: 10 }}>Transaction path</div>
            {attr?.path?.length ? (
              <div>
                {attr.path.map((address, i) => {
                  const addrLower = address.toLowerCase();
                  const isTargetRole = Boolean(targetAddrLower && addrLower === targetAddrLower);
                  const isVaspRole = Boolean(vaspAddrLower && addrLower === vaspAddrLower);
                  const roleColor = isTargetRole ? 'var(--accent)' : isVaspRole ? 'var(--good)' : 'var(--ink-1)';
                  const roleTag = isTargetRole ? 'TARGET' : isVaspRole ? (vaspEntity?.title || attr.vasp_name || 'VASP').toUpperCase() : null;
                  return (
                    <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '8px 0' }}>
                      <span className="mono" style={{ width: 16, color: 'var(--ink-3)', fontSize: 10 }}>{i}</span>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        {roleTag && (
                          <div className="mono" style={{ fontSize: 9, color: roleColor, letterSpacing: '.08em', marginBottom: 2 }}>
                            {roleTag}
                          </div>
                        )}
                        <span className="mono" style={{ fontSize: 10, color: roleColor, overflowWrap: 'anywhere' }}>{address}</span>
                      </div>
                    </div>
                  );
                })}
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
            {analysis?.risk_assessment?.known_risk_match && analysis?.risk_assessment?.known_risk_evidence && (
              <div
                style={{
                  padding: '10px 12px',
                  marginBottom: 10,
                  background: 'rgba(239, 76, 76, 0.12)',
                  border: '1px solid rgba(239, 76, 76, 0.5)',
                  borderRadius: 5,
                  fontSize: 11,
                }}
              >
                <div className="mono" style={{ color: 'var(--crit)', fontWeight: 700, fontSize: 10, letterSpacing: '.08em', textTransform: 'uppercase' }}>
                  Confirmed Threat · {analysis.risk_assessment.known_risk_evidence.sanction_type || 'SANCTIONED'}
                </div>
                <div style={{ color: 'var(--ink-0)', fontWeight: 600, marginTop: 4 }}>
                  {analysis.risk_assessment.known_risk_evidence.entity_name || 'Sanctioned / Exploiter Entity'}
                </div>
                {analysis.risk_assessment.known_risk_evidence.description && (
                  <div style={{ color: 'var(--ink-2)', fontSize: 10, marginTop: 3 }}>
                    {analysis.risk_assessment.known_risk_evidence.description}
                  </div>
                )}
              </div>
            )}
            <div className="panel" style={{ padding: 12, border: '1px solid var(--line-strong)', borderRadius: 5 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: isScoreCapped ? 4 : 10 }}>
                <span style={{ color: 'var(--ink-2)' }}>Risk score</span>
                <strong style={{ color: riskColor, fontSize: 22 }}>{risk}<small style={{ color: 'var(--ink-3)', fontSize: 11 }}>/100</small></strong>
              </div>
              {isScoreCapped && (
                <div className="mono" style={{ textAlign: 'right', fontSize: 10, color: 'var(--ink-3)', marginBottom: 8 }}>
                  raw +{rawScoreTotal} → capped at 100
                </div>
              )}
              <div style={{ height: 4, background: 'var(--bg-3)', marginBottom: 12 }}>
                <div style={{ width: `${risk}%`, height: '100%', background: riskColor }}/>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span className="mono" style={{ fontSize: 10, color: 'var(--ink-2)', textTransform: 'uppercase' }}>{analysis?.risk_assessment?.risk_level ?? 'unknown'} risk</span>
                {analysis?.risk_assessment?.known_risk_match ? (
                  <span className="mono" style={{ fontSize: 10, color: 'var(--crit)' }}>
                    Direct {analysis.risk_assessment.known_risk_evidence?.sanction_type || 'OFAC'} match
                  </span>
                ) : analysis?.risk_assessment?.graph_features?.min_hop_to_risky_address != null ? (
                  <span className="mono" style={{ fontSize: 10, color: 'var(--crit)' }}>
                    {analysis.risk_assessment.graph_features.min_hop_to_risky_address}-hop to risky entity
                  </span>
                ) : null}
              </div>
              {factors.length > 0 && (
                <div style={{ marginTop: 12 }}>
                  {factors.map((factor, i) => (
                    <div key={i} style={{ padding: '7px 8px', margin: '6px 0', background: 'var(--bg-2)', borderRadius: 4, fontSize: 10 }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                        <b style={{ color: 'var(--ink-1)', textTransform: factor.label || factor.type === 'mixer_exposure_2hop' || factor.type === 'sanctioned_exposure_2hop' ? undefined : 'capitalize' }}>
                          {factor.type === 'mixer_exposure_2hop'
                            ? 'Mixer exposure (2-hop) — not evidence of involvement'
                            : factor.type === 'sanctioned_exposure_2hop'
                              ? 'Sanctioned exposure (2-hop) — not evidence of involvement'
                              : (factor.label || (factor.type ?? 'factor').replace(/_/g, ' '))}
                        </b>
                        <span style={{ color: 'var(--crit)', whiteSpace: 'nowrap' }}>+{factor.score ?? 0}</span>
                      </div>
                      {factor.description && <div style={{ color: 'var(--ink-3)', marginTop: 3 }}>{factor.description}</div>}
                    </div>
                  ))}
                </div>
              )}
            </div>

            {hasModelSignal && (
              <div className="panel" style={{ padding: 12, border: '1px solid var(--line-strong)', borderRadius: 5, marginTop: 10 }}>
                <div className="panel-title" style={{ marginBottom: 10 }}>
                  <ShieldAlert size={14} color="var(--accent)"/> Behavioral model
                </div>
                {mlInTrainingSet && (
                  <div
                    className="mono"
                    style={{
                      marginBottom: 10,
                      padding: '6px 8px',
                      borderRadius: 4,
                      fontSize: 10,
                      color: 'var(--warn)',
                      background: 'rgba(245, 165, 36, 0.1)',
                      border: '1px solid rgba(245, 165, 36, 0.45)',
                    }}
                  >
                    Training sample — not independent evidence
                  </div>
                )}

                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, marginBottom: 5 }}>
                  <span style={{ color: 'var(--ink-2)' }}>Supervised risk probability</span>
                  <strong style={{ color: 'var(--ink-1)' }}>
                    {supervisedAvailable && supervised !== null ? `${(supervised * 100).toFixed(1)}%` : 'unavailable'}
                  </strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, marginBottom: 5 }}>
                  <span style={{ color: 'var(--ink-2)' }}>Anomaly score</span>
                  <strong style={{ color: 'var(--ink-1)' }}>
                    {anomaly !== null ? `${anomaly.toFixed(1)}/100` : '—'}
                  </strong>
                </div>
                {evidenceQuality && (
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, marginBottom: 5 }}>
                    <span style={{ color: 'var(--ink-2)' }}>Evidence quality</span>
                    <strong style={{ color: 'var(--ink-1)', textTransform: 'capitalize' }}>{evidenceQuality}</strong>
                  </div>
                )}
                {completeness !== null && (
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11 }}>
                    <span style={{ color: 'var(--ink-2)' }}>Data completeness</span>
                    <strong style={{ color: 'var(--ink-1)' }}>{(completeness * 100).toFixed(0)}%</strong>
                  </div>
                )}

                {attributions.length > 0 && (
                  <div style={{ marginTop: 12 }}>
                    <div className="mono" style={{ fontSize: 9, color: 'var(--ink-3)', textTransform: 'uppercase', marginBottom: 6 }}>
                      Top feature contributions
                    </div>
                    {attributions.map((a, i) => (
                      <div key={i} style={{ padding: '7px 8px', margin: '6px 0', background: 'var(--bg-2)', borderRadius: 4, fontSize: 10 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                          <b style={{ color: 'var(--ink-1)' }}>{a.feature.replace(/_/g, ' ')}</b>
                          <span style={{ color: a.contribution >= 0 ? 'var(--crit)' : 'var(--good)' }}>
                            {a.contribution >= 0 ? '+' : ''}{a.contribution.toFixed(3)}
                          </span>
                        </div>
                        {a.value !== undefined && Number.isFinite(a.value) && (
                          <div style={{ color: 'var(--ink-3)', marginTop: 3 }}>
                            value {Number(a.value).toFixed(2)} · {a.direction === 'decreases_risk' ? 'lowers risk' : 'raises risk'}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {analysis?.ml_intelligence?.available && (
              <div className="panel" style={{ padding: 12, border: '1px solid var(--line-strong)', borderRadius: 5, marginTop: 10 }}>
                <div className="panel-title" style={{ marginBottom: 10 }}>
                  <Cpu size={14} color="var(--info)" /> Spark ML Intelligence
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, marginBottom: 5 }}>
                  <span style={{ color: 'var(--ink-2)' }}>Spark anomaly score</span>
                  <strong className="mono" style={{ color: analysis.ml_intelligence.anomaly_detection?.is_anomalous ? 'var(--crit)' : 'var(--ink-1)' }}>
                    {analysis.ml_intelligence.anomaly_detection?.anomaly_score != null
                      ? `${analysis.ml_intelligence.anomaly_detection.anomaly_score}/100`
                      : '—'}
                  </strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, marginBottom: 5 }}>
                  <span style={{ color: 'var(--ink-2)' }}>Predicted category</span>
                  <strong style={{ color: 'var(--accent)' }}>
                    {analysis.ml_intelligence.classification?.predicted_category ?? '—'}
                  </strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, marginBottom: 6 }}>
                  <span style={{ color: 'var(--ink-2)' }}>Behavioural cluster</span>
                  <strong className="mono" style={{ color: 'var(--info)' }}>
                    {analysis.ml_intelligence.clustering?.cluster_id != null
                      ? `#${analysis.ml_intelligence.clustering.cluster_id}`
                      : '—'}
                  </strong>
                </div>
                <div style={{ fontSize: 10, color: 'var(--ink-3)', lineHeight: 1.4 }}>
                  Independent of VASP attribution confidence; behavioural clusters do not establish common ownership.
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
