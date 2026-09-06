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

  // Health check
  async healthCheck() {
    const response = await this.client.get('/health');
    return response.data;
  }
}

export const apiClient = new APIClient();
export default apiClient;
