import apiClient, { type CaseRecord } from './api';

interface Activity<K, D> {
  id: string;
  kind: K;
  detail: D;
  created_at: string | null;
}

interface EvidenceTransfer {
  source: string | null;
  target: string | null;
  value: number | null;
  asset: string | null;
  timestamp: string | null;
  block_number: number | null;
  status: string | null;
}

export type NoteActivity = Activity<'note', { body: string }>;
export type EvidenceActivity = Activity<'evidence', {
  tx_hash: string;
  chain: string;
  analysis_id: string;
  source?: 'saved_analysis' | 'graph_index';
  transfers: EvidenceTransfer[];
}>;
type StatusActivity = Activity<'status', { from: CaseRecord['status'] | null; to: CaseRecord['status'] }>;
type CreatedActivity = Activity<'created', Record<string, never>>;

export type CaseActivity = NoteActivity | EvidenceActivity | StatusActivity | CreatedActivity;

export interface CaseWorkspace {
  case: CaseRecord;
  activity: CaseActivity[];
  report_draft: string;
}

export function pinCaseTransaction(caseId: string, txHash: string) {
  return apiClient.pinCaseEvidence(caseId, txHash);
}
