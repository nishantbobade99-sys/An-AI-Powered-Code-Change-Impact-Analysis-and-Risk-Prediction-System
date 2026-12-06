export interface User {
  id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  github_username?: string | null;
  has_github_token: boolean;
  created_at: string;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  expires_at: string;
  user: User;
}

export interface Project {
  id: string;
  name: string;
  description?: string | null;
  source_type: 'github' | 'zip';
  default_branch?: string | null;
  ignored_dirs: string[];
  latest_version_id?: string | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface ProjectVersion {
  id: string;
  project_id: string;
  version_label: string;
  source_kind: string;
  commit_sha?: string | null;
  branch_name?: string | null;
  pr_number?: number | null;
  base_commit_sha?: string | null;
  upload_status: string;
  file_count: number;
  analyzed_file_count: number;
  skipped_file_count: number;
  total_size_bytes: number;
  summary: Record<string, unknown>;
  created_at: string;
}

export interface LanguageStat {
  language: string;
  file_count: number;
  line_count: number;
  percentage: number;
  parser_support: string;
}

export interface FrameworkStat {
  name: string;
  category: string;
  language: string;
  confidence: string;
  evidence_file: string;
}

export interface ProjectSymbol {
  id: string;
  symbol_uid: string;
  name: string;
  qualified_name: string;
  symbol_type: string;
  file_path: string;
  signature?: string | null;
  start_line: number;
  end_line: number;
  metadata: Record<string, unknown>;
}

export interface DirectoryTreeNode {
  name: string;
  path: string;
  type: 'directory' | 'file';
  children?: DirectoryTreeNode[];
}

export interface ProjectOverview {
  project: Project;
  repository?: {
    id: string;
    provider: string;
    url: string;
    owner: string;
    repo_name: string;
    is_private: boolean;
    default_branch?: string | null;
    metadata: Record<string, unknown>;
  } | null;
  latest_version?: ProjectVersion | null;
  versions: ProjectVersion[];
  languages: LanguageStat[];
  frameworks: FrameworkStat[];
  inventory: {
    total_files?: number;
    analyzed_files?: number;
    skipped_files?: number;
    functions_count?: number;
    classes_count?: number;
    api_endpoints_count?: number;
    dependencies_manifest_count?: number;
    dependencies_manifest?: Array<{ ecosystem: string; name: string; version: string; source: string }>;
    dependency_edges_count?: number;
    test_files_count?: number;
    test_cases_count?: number;
    parse_failures?: number;
    graph_metrics?: {
      node_count: number;
      edge_count: number;
      connected_components: number;
      top_central_nodes: Array<{
        symbol_uid: string;
        name: string;
        file_path: string;
        symbol_type: string;
        degree_centrality: number;
        betweenness_centrality: number;
        in_degree: number;
        out_degree: number;
      }>;
    };
  };
  directory_tree: DirectoryTreeNode[];
  api_endpoints: ProjectSymbol[];
  db_models: ProjectSymbol[];
  test_summary: {
    total_test_files: number;
    total_test_cases: number;
    frameworks: string[];
    test_files: Array<{ file_path: string; framework: string; test_count: number }>;
  };
  warnings: string[];
}

export interface DashboardMetrics {
  total_projects: number;
  projects_analyzed: number;
  files_analyzed: number;
  dependencies_discovered: number;
  total_change_analyses: number;
  high_risk_changes: number;
  test_recommendations: number;
  risk_distribution: Array<{ category: string; count: number }>;
  language_distribution: Array<{ language: string; files: number }>;
  recent_projects: Project[];
  recent_changes: Array<{
    id: string;
    project_id: string;
    project_name: string;
    title: string;
    compare_mode: string;
    risk_score: number | null;
    risk_category: string | null;
    created_at: string;
  }>;
  recent_activity: Array<{
    id: string;
    action: string;
    resource_type: string;
    resource_id?: string | null;
    created_at: string;
  }>;
}

export interface AnalysisJob {
  id: string;
  project_id: string;
  version_id?: string | null;
  job_type: string;
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';
  current_stage: string;
  progress_percent: number;
  stages: Array<{ stage: string; progress: number; timestamp: string }>;
  error_message?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
}

export interface GraphNodeData {
  id: string;
  symbol_uid: string;
  label: string;
  qualified_name: string;
  node_type: string;
  file_path: string;
  language: string;
  start_line: number;
  end_line: number;
  signature?: string | null;
  in_degree: number;
  out_degree: number;
  centrality: number;
  metadata: Record<string, unknown>;
}

export interface GraphEdgeData {
  id: string;
  source: string;
  target: string;
  edge_type: string;
  confidence: string;
  evidence?: string | null;
  source_file?: string | null;
  source_line?: number | null;
}

export interface DependencyGraph {
  project_id: string;
  version_id: string;
  total_nodes: number;
  total_edges: number;
  truncated: boolean;
  nodes: GraphNodeData[];
  edges: GraphEdgeData[];
  metrics: Record<string, unknown>;
}

export interface ComponentDetail {
  node: GraphNodeData;
  incoming_dependencies: Array<{
    id: string;
    symbol_uid: string;
    name: string;
    qualified_name: string;
    symbol_type: string;
    file_path: string;
    edge_type: string;
    confidence: string;
    evidence: string;
    source_line?: number | null;
  }>;
  outgoing_dependencies: Array<{
    id: string;
    symbol_uid: string;
    name: string;
    qualified_name: string;
    symbol_type: string;
    file_path: string;
    edge_type: string;
    confidence: string;
    evidence: string;
    source_line?: number | null;
  }>;
  transitive_dependents_count: number;
  transitive_dependencies_count: number;
}

export interface ChangedFileItem {
  file_path: string;
  change_type: string;
  previous_path?: string | null;
  lines_added: number;
  lines_deleted: number;
  diff_text: string;
  before_lines?: string[];
  after_lines?: string[];
}

export interface ChangedSymbolItem {
  id: string;
  file_path: string;
  symbol_uid: string;
  symbol_name: string;
  symbol_type: string;
  change_type: string;
  lines_added: number;
  lines_deleted: number;
  before_signature?: string | null;
  after_signature?: string | null;
}

export interface ImpactedComponentItem {
  id: string;
  symbol_uid: string;
  component_name: string;
  file_path: string;
  component_type: string;
  impact_level: 'direct' | 'indirect';
  impact_category: string;
  distance: number;
  direction: string;
  relationship_type: string;
  dependency_path: string[];
  criticality: 'low' | 'medium' | 'high' | 'critical';
  confidence: string;
  evidence: string;
  explanation: string;
}

export interface RiskFactorItem {
  factor_key: string;
  factor_name: string;
  raw_value: number;
  normalized_score: number;
  weight: number;
  weighted_contribution: number;
  basis: 'measured_fact' | 'heuristic_estimate';
  explanation: string;
}

export interface RiskAssessment {
  id: string;
  overall_score: number;
  risk_category: 'low' | 'medium' | 'high' | 'critical';
  thresholds: Record<string, number>;
  weights: Record<string, number>;
  summary: string;
  recommended_actions: string[];
  model_type: string;
  facts_vs_heuristics: {
    measured_facts: string[];
    heuristic_estimates: string[];
    ai_interpretations: string[];
  };
  factors: RiskFactorItem[];
}

export interface TestRecommendationItem {
  id: string;
  test_file_path: string;
  test_name: string;
  framework: string;
  priority: 'critical' | 'high' | 'medium' | 'low';
  rank_score: number;
  mapping_type: 'confirmed' | 'inferred' | 'ai_suggestion';
  reason: string;
  related_components: string[];
  expected_purpose: string;
  is_ai_suggested: boolean;
  suggested_scenario?: {
    scenario: string;
    preconditions: string;
    expected_outcome: string;
    edge_cases: string[];
    related_module: string;
    disclaimer: string;
  } | null;
}

export interface ChangeAnalysisDetail {
  id: string;
  project_id: string;
  compare_mode: string;
  title: string;
  base_ref?: string | null;
  head_ref?: string | null;
  base_version_id?: string | null;
  head_version_id?: string | null;
  summary: Record<string, unknown>;
  changed_files: ChangedFileItem[];
  changed_symbols: ChangedSymbolItem[];
  impacted_components: ImpactedComponentItem[];
  risk_assessment?: RiskAssessment | null;
  test_recommendations: TestRecommendationItem[];
  coverage_gaps: Array<{
    symbol_uid: string;
    component_name: string;
    file_path: string;
    component_type: string;
    reason: string;
  }>;
  created_at: string;
}

export interface AIExplanationItem {
  id: string;
  project_id: string;
  change_id?: string | null;
  query_type: string;
  prompt_summary: string;
  response_text: string;
  citations: Array<{ type: string; label: string; file_path: string; distance?: number }>;
  provider: string;
  model: string;
  status: string;
  created_at: string;
}

export interface ReportItem {
  id: string;
  project_id: string;
  version_id?: string | null;
  change_id?: string | null;
  title: string;
  report_type: string;
  report_data: Record<string, unknown>;
  limitations: string[];
  created_at: string;
}
