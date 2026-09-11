// API client for connecting to backend
import axios, { AxiosInstance } from 'axios';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

class APIClient {
  private client: AxiosInstance;

  constructor() {
    this.client = axios.create({
      baseURL: API_URL,
      timeout: 30000,
      headers: {
        'Content-Type': 'application/json',
      },
    });
  }

  // Analysis endpoints
  async analyzeWallet(data: {
    wallet_address: string;
    chain?: string;
    max_depth?: number;
    case_id?: string;
  }) {
    // POST returns immediately — the heavy trace runs as a background task
    const response = await this.client.post('/api/v1/analyze', data);
    return response.data;
  }

  async getAnalysisResult(analysisId: string) {
    const response = await this.client.get(`/api/v1/analysis/${analysisId}`);
    return response.data;
  }

  async getSupportedChains() {
    const response = await this.client.get('/api/v1/supported-chains');
    return response.data;
  }

  async validateAddress(address: string, chain?: string) {
    const response = await this.client.post('/api/v1/validate-address', null, {
      params: { address, chain },
    });
    return response.data;
  }

  async getWalletInfo(chain: string, address: string) {
    const response = await this.client.get(`/api/v1/wallet/${chain}/${address}`);
    return response.data;
  }

  // Case endpoints. Cases are created from a wallet analysis and store
  // the owner name, timeframe and a snapshot of the analysis data so the
  // transaction graph can be reopened later.
  async createCase(data: { analysis_id: string; owner_name: string; timeframe?: string }) {
    const response = await this.client.post('/api/v1/cases', data);
    return response.data as { already_exists: boolean; case: CaseRecord };
  }

  async listCases(params?: {
    search?: string;
    status?: string;
    no_owner?: boolean;
  }) {
    const response = await this.client.get('/api/v1/cases', { params });
    return response.data as { cases: CaseRecord[]; count: number };
  }

  async getCase(caseId: string) {
    const response = await this.client.get(`/api/v1/cases/${caseId}`);
    return response.data as CaseRecord;
  }

  async updateCaseStatus(caseId: string, status: 'open' | 'investigation' | 'closed') {
    const response = await this.client.patch(`/api/v1/cases/${caseId}`, { status });
    return response.data as CaseRecord;
  }

  async deleteCase(caseId: string) {
    const response = await this.client.delete(`/api/v1/cases/${caseId}`);
    return response.data as { deleted: boolean; id: string; case_number: string };
  }

  async downloadCase(caseId: string) {
    // Streams the JSON as text so the caller can trigger a browser save
    // without depending on the response object staying in scope.
    const response = await this.client.get(`/api/v1/cases/${caseId}/download`, {
      responseType: 'text',
      transformResponse: [(data) => data],
    });
    return response.data as string;
  }

  // Health check
  async healthCheck() {
    const response = await this.client.get('/health');
    return response.data;
  }
}

export interface CaseRecord {
  id: string;
  case_number: string;
  title: string;
  description: string | null;
  status: 'open' | 'investigation' | 'closed';
  priority: 'critical' | 'high' | 'medium' | 'low';
  owner_name: string | null;
  wallet_address: string | null;
  chain: string | null;
  timeframe: string | null;
  primary_analysis_id: string | null;
  created_at: string | null;
  updated_at: string | null;
  analysis: CaseAnalysisSummary | null;
}

export interface CaseAnalysisSummary {
  analysis_id: string;
  status: string;
  chain: string;
  wallet_address: string;
  vasp_name: string | null;
  vasp_type: string | null;
  confidence_score: number | null;
  hops: number | null;
  deposit_address: string | null;
  transaction_path: unknown;
  risk_score: number | null;
  risk_level: string | null;
  risk_factors: unknown;
  wallet_balance: number | null;
  tx_count: number | null;
  graph: { node_count: number; edge_count: number };
  created_at: string | null;
  completed_at: string | null;
  error_message: string | null;
}

export const apiClient = new APIClient();
export default apiClient;
