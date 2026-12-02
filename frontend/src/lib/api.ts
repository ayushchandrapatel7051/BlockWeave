// API client for connecting to backend
import axios, { AxiosInstance } from 'axios';
import type { CaseWorkspace, EvidenceActivity, NoteActivity } from './case-workspace';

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

  async getAnalysisResult(analysisId: string, signal?: AbortSignal) {
    const response = await this.client.get(`/api/v1/analysis/${encodeURIComponent(analysisId)}`, { signal });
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
  }, signal?: AbortSignal) {
    const response = await this.client.get('/api/v1/cases', { params, signal });
    return response.data as { cases: CaseRecord[]; count: number };
  }

  async getCase(caseId: string, signal?: AbortSignal) {
    const response = await this.client.get(`/api/v1/cases/${encodeURIComponent(caseId)}`, { signal });
    return response.data as CaseRecord;
  }

  async listProviders(signal: AbortSignal) {
    const response = await this.client.get<ProviderDirectory>('/api/v1/providers', { signal });
    return response.data;
  }

  async getProviderDetails(name: string, signal: AbortSignal, options?: { chain?: string; offset?: number; limit?: number }) {
    const response = await this.client.get<ProviderDetails>('/api/v1/providers/details', { params: { name, ...options }, signal });
    return response.data;
  }

  async getCaseWorkspace(caseId: string, signal?: AbortSignal) {
    const response = await this.client.get<CaseWorkspace>(`/api/v1/cases/${caseId}/workspace`, { signal });
    return response.data;
  }

  async addCaseNote(caseId: string, body: string, requestId: string) {
    const response = await this.client.post<NoteActivity>(`/api/v1/cases/${caseId}/notes`, {
      body,
      request_id: requestId,
    });
    return response.data;
  }

  async pinCaseEvidence(caseId: string, txHash: string) {
    const response = await this.client.post<EvidenceActivity>(`/api/v1/cases/${caseId}/evidence`, { tx_hash: txHash });
    return response.data;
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
    const response = await this.client.get('/health', { timeout: 5000 });
    return response.data;
  }

  async searchWorkspace(query: string, signal: AbortSignal) {
    const response = await this.client.get('/api/v1/search', { params: { q: query }, signal, timeout: 8000 });
    return response.data as WorkspaceSearchResults;
  }

  // Big Data (Hadoop HDFS + Apache Spark) & Spark MLlib endpoints
  async getBigDataStatus() {
    const response = await this.client.get('/api/v1/bigdata/status');
    return response.data as BigDataStatusResponse;
  }

  async startBigDataJob(payload: {
    job_type:
      | 'full_pipeline'
      | 'transaction_analytics'
      | 'wallet_aggregation'
      | 'ml_training'
      | 'batch_scoring'
      | 'benchmark';
    network?: string | null;
    wallet_address?: string | null;
    ingest_sample_dataset?: boolean;
    retrain_models?: boolean;
    run_benchmark?: boolean;
    dataset_sizes?: number[];
  }) {
    const response = await this.client.post('/api/v1/bigdata/jobs/analyze', payload);
    return response.data as { job_id: string; job_type: string; status: string; message: string };
  }

  async listBigDataJobs(limit = 25) {
    const response = await this.client.get('/api/v1/bigdata/jobs', { params: { limit } });
    return response.data as { jobs: SparkJobRecord[]; count: number };
  }

  async getBigDataJob(jobId: string) {
    const response = await this.client.get(`/api/v1/bigdata/jobs/${jobId}`);
    return response.data as SparkJobRecord;
  }

  async getBigDataAnalytics(params?: { network?: string; refresh?: boolean }) {
    const response = await this.client.get('/api/v1/bigdata/analytics', { params });
    return response.data as TransactionAnalyticsSummary;
  }

  async getBigDataAnomalies(params?: {
    network?: string;
    only_anomalous?: boolean;
    limit?: number;
  }) {
    const response = await this.client.get('/api/v1/bigdata/anomalies', { params });
    return response.data as {
      algorithm: string | null;
      model_version: string | null;
      count: number;
      wallets: AnomalyWalletRow[];
    };
  }

  async getBigDataClassifications(params?: {
    network?: string;
    category?: string;
    limit?: number;
  }) {
    const response = await this.client.get('/api/v1/bigdata/classifications', { params });
    return response.data as {
      algorithm: string | null;
      model_version: string | null;
      count: number;
      wallets: ClassificationWalletRow[];
    };
  }

  async getBigDataClusters(network?: string) {
    const response = await this.client.get('/api/v1/bigdata/clusters', {
      params: network ? { network } : undefined,
    });
    return response.data as WalletClustersResponse;
  }

  async getBigDataEvaluation() {
    const response = await this.client.get('/api/v1/bigdata/evaluation');
    return response.data as MLEvaluationResponse;
  }

  async getWalletBigDataIntelligence(walletAddress: string, network = 'ethereum') {
    const response = await this.client.get(
      `/api/v1/bigdata/wallets/${encodeURIComponent(walletAddress)}/intelligence`,
      { params: { network } }
    );
    return response.data as WalletMLIntelligence;
  }
}

export interface WorkspaceSearchResults {
  cases: { id: string; number: string; title: string }[];
  wallets: { analysis_id: string | null; address: string; chain: string; label: string | null }[];
  providers: { name: string; address: string }[];
}

export interface ProviderDetails {
  checked_at: string;
  last_verified: string | null;
  wallet_count: number;
  wallets: {
    id: number;
    address: string;
    chain: string;
    address_type: string | null;
    source: string | null;
    verified: boolean;
    last_verified: string | null;
    flags: { id: number; label: string | null; kind: string | null; source: string | null; listed_at: string | null }[];
  }[];
  cases: { id: string; number: string; title: string; status: CaseRecord['status'] }[];
}

export interface ProviderCoverage {
  name: string;
  aliases: string[];
  types: string[];
  chains: Record<string, { wallet_count: number; verified_count: number }>;
}

export interface ProviderDirectory {
  checked_at: string;
  providers: ProviderCoverage[];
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
  vasp_address?: string | null;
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

export interface BigDataStatusResponse {
  hdfs: {
    hdfs_connected: boolean;
    storage_backend: string;
    namenode_url: string;
    webhdfs_url: string;
    base_path: string;
  };
  storage: {
    raw_transactions_bytes: number;
    raw_transactions_files: number;
    storage_backend: string;
  };
  spark: {
    spark_available: boolean;
    session_active?: boolean;
    spark_version?: string;
    configured_master?: string;
    active_master?: string | null;
    app_name?: string;
    default_parallelism?: number;
  };
  models: {
    models?: Record<string, { latest?: string | null; versions?: Record<string, unknown> }>;
    updated_at?: string | null;
  };
  supported_networks: string[];
}

export interface SparkJobRecord {
  job_id: string;
  job_type: string;
  status: 'queued' | 'running' | 'completed' | 'failed';
  network: string | null;
  progress_message: string | null;
  records_processed: number | null;
  duration_seconds: number | null;
  error_message: string | null;
  created_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  result?: Record<string, unknown> | null;
}

export interface TransactionAnalyticsSummary {
  generated_at: string;
  network_filter: string | null;
  total_transactions: number;
  unique_wallets: number;
  total_volume: number;
  total_fees: number;
  avg_transaction_amount: number;
  max_transaction_amount?: number;
  earliest_tx?: string | null;
  latest_tx?: string | null;
  networks: Array<{
    network: string;
    tx_count: number;
    total_volume: number;
    avg_amount: number;
    total_fees: number;
    unique_senders: number;
    unique_receivers: number;
  }>;
  daily_series: Array<{ date: string; tx_count: number; volume: number }>;
  hourly_distribution: Array<{ hour_utc: number; tx_count: number; volume: number }>;
  dataset_bytes: number;
  dataset_files?: number;
  storage_backend: string;
  hdfs_connected: boolean;
  processing_duration_seconds: number;
  throughput_tx_per_sec: number;
  ingestion_batches?: Array<{
    batch_id: string;
    source: string;
    timestamp: string;
    new_records_ingested: number;
    duplicate_records_skipped: number;
    rejected_count: number;
    duration_seconds: number;
  }>;
}

export interface AnomalyWalletRow {
  wallet_address: string;
  network: string;
  anomaly_score: number | null;
  is_anomalous: boolean | null;
  centroid_distance: number | null;
  predicted_category: string | null;
  risk_probability: number | null;
  cluster_id: number | null;
  total_tx_count: number | null;
  total_volume: number;
  unique_counterparties: number | null;
  suspicious_patterns: string[];
}

export interface ClassificationWalletRow {
  wallet_address: string;
  network: string;
  predicted_category: string | null;
  risk_probability: number | null;
  anomaly_score: number | null;
  cluster_id: number | null;
  total_tx_count: number | null;
  total_volume: number;
  unique_counterparties: number | null;
}

export interface WalletClustersResponse {
  available: boolean;
  algorithm: string;
  model_version: string | null;
  silhouette_score: number | null;
  disclaimer: string;
  clusters: Array<{
    cluster_id: number;
    label: string;
    wallet_count: number;
    avg_tx_count: number;
    avg_volume: number;
    avg_counterparties: number;
    avg_tx_frequency_per_day: number;
    avg_suspicious_ratio: number;
    sample_wallets?: string[];
  }>;
}

export interface SupervisedModelMetric {
  algorithm: string;
  accuracy: number;
  precision: number;
  recall: number;
  f1_score: number;
  roc_auc: number | null;
  training_time_seconds: number;
  inference_time_seconds: number;
  inference_ms_per_wallet: number;
  confusion_matrix: number[][];
  class_labels: string[];
  roc_curve?: Array<{ fpr: number; tpr: number; threshold: number }>;
  feature_importances?: Record<string, number>;
}

export interface MLEvaluationResponse {
  available: boolean;
  message?: string;
  generated_at?: string;
  dataset_provenance?: string;
  supervised?: {
    dataset_provenance: string;
    total_samples: number;
    train_samples: number;
    test_samples: number;
    num_classes: number;
    class_distribution: Record<string, number>;
    best_algorithm: string;
    best_metrics: SupervisedModelMetric;
    model_comparison: SupervisedModelMetric[];
    measurement_type: string;
  };
  anomaly_detection?: {
    fit_summary: Record<string, unknown>;
    spark_kmeans_distance_evaluation: {
      algorithm: string;
      test_samples: number;
      positive_samples: number;
      roc_auc: number | null;
      pr_auc: number | null;
      precision: number;
      recall: number;
      f1_score: number;
      confusion_matrix: number[][];
    };
    isolation_forest_comparison?: {
      algorithm: string;
      test_samples: number;
      positive_samples: number;
      roc_auc: number | null;
      pr_auc: number | null;
      precision: number;
      recall: number;
      f1_score: number;
      confusion_matrix: number[][];
    };
  };
  clustering?: {
    algorithm: string;
    k: number;
    wallets_clustered: number;
    silhouette_score: number | null;
    disclaimer: string;
  };
  benchmark?: {
    generated_at: string;
    spark_master: string;
    spark_default_parallelism: number;
    measurement_type: string;
    theoretical_scalability_notes: string;
    measured_runs: Array<{
      dataset_size_tx: number;
      wallets_aggregated: number;
      python_seconds: number;
      spark_seconds: number;
      python_throughput_tx_per_sec: number;
      spark_throughput_tx_per_sec: number;
      spark_vs_python_speedup: number;
    }>;
  } | null;
}

export interface WalletMLIntelligence {
  available: boolean;
  wallet_address: string;
  network: string;
  source: string;
  message?: string;
  anomaly_detection?: {
    anomaly_score: number | null;
    is_anomalous: boolean | null;
    centroid_distance: number | null;
    algorithm: string;
    model_version: string | null;
    suspicious_patterns: string[];
  };
  classification?: {
    predicted_category: string | null;
    risk_probability: number | null;
    algorithm: string | null;
    model_version: string | null;
  };
  clustering?: {
    cluster_id: number | null;
    cluster_label: string | null;
    algorithm: string;
    model_version: string | null;
    disclaimer: string;
  };
  behavioural_features?: Record<string, number | string | null>;
  graph_vasp_context?: {
    vasp_attributed: boolean;
    vasp_name: string | null;
    vasp_attribution_confidence: number | null;
    vasp_hops: number | null;
    graph_node_count: number;
    graph_edge_count: number;
    neo4j_connected_vasps: Array<{ vasp_name: string; vasp_address: string; hops: number }>;
    separation_policy: string;
  };
  evaluated_at?: string;
  duration_seconds?: number;
}

export const apiClient = new APIClient();
export default apiClient;
