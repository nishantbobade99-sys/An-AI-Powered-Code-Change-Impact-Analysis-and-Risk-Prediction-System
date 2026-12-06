import { useAuthStore } from '../stores/authStore';
import type {
  AIExplanationItem,
  AnalysisJob,
  AuthTokenResponse,
  ChangeAnalysisDetail,
  ComponentDetail,
  DashboardMetrics,
  DependencyGraph,
  Project,
  ProjectOverview,
  ReportItem,
  User,
} from '../types/api';

const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api/v1';

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = useAuthStore.getState().token;
  const headers = new Headers(init.headers || {});
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (!(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const resp = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  });

  if (resp.status === 401) {
    useAuthStore.getState().clearAuth();
  }

  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`;
    try {
      const data = await resp.json();
      if (typeof data.detail === 'string') {
        detail = data.detail;
      } else if (Array.isArray(data.detail)) {
        detail = data.detail.map((d: { msg?: string }) => d.msg || 'Validation error').join('; ');
      }
    } catch {
      // ignore json parse error
    }
    throw new ApiError(detail, resp.status);
  }

  if (resp.status === 204) {
    return undefined as T;
  }
  return (await resp.json()) as T;
}

export const api = {
  // Auth
  register: (payload: { email: string; full_name: string; password: string }) =>
    request<AuthTokenResponse>('/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  login: (payload: { email: string; password: string }) =>
    request<AuthTokenResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  logout: () => request<{ message: string }>('/auth/logout', { method: 'POST' }),
  getMe: () => request<User>('/auth/me'),
  updateProfile: (payload: { full_name?: string; github_username?: string; github_token?: string }) =>
    request<User>('/auth/me', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  requestPasswordReset: (email: string) =>
    request<{ message: string; reset_token_preview?: string | null }>('/auth/password-reset/request', {
      method: 'POST',
      body: JSON.stringify({ email }),
    }),
  confirmPasswordReset: (payload: { email: string; reset_token: string; new_password: string }) =>
    request<{ message: string }>('/auth/password-reset/confirm', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // Dashboard & Projects
  getDashboard: () => request<DashboardMetrics>('/projects/dashboard'),
  listProjects: () => request<Project[]>('/projects'),
  getProjectOverview: (projectId: string, versionId?: string) =>
    request<ProjectOverview>(
      `/projects/${projectId}${versionId ? `?version_id=${encodeURIComponent(versionId)}` : ''}`
    ),
  deleteProject: (projectId: string) =>
    request<{ message: string }>(`/projects/${projectId}`, { method: 'DELETE' }),
  getProjectFiles: (projectId: string, versionId?: string) =>
    request<
      Array<{
        id: string;
        file_path: string;
        language: string;
        size_bytes: number;
        line_count: number;
        is_test: boolean;
        parse_status: string;
        parse_error?: string | null;
      }>
    >(`/projects/${projectId}/files${versionId ? `?version_id=${encodeURIComponent(versionId)}` : ''}`),
  getFileContent: (projectId: string, filePath: string, versionId?: string) =>
    request<{ file_path: string; content: string }>(
      `/projects/${projectId}/files/content?file_path=${encodeURIComponent(filePath)}${
        versionId ? `&version_id=${encodeURIComponent(versionId)}` : ''
      }`
    ),
  getProjectGraph: (
    projectId: string,
    params: {
      node_type?: string;
      language?: string;
      search?: string;
      focus_uid?: string;
      direction?: string;
      depth?: number;
      max_nodes?: number;
    } = {}
  ) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '') qs.set(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return request<DependencyGraph>(`/projects/${projectId}/graph${suffix}`);
  },
  getComponentDetail: (projectId: string, componentId: string) =>
    request<ComponentDetail>(`/projects/${projectId}/components/${encodeURIComponent(componentId)}`),

  // GitHub
  validateGitHub: (payload: { url: string; access_token?: string }) =>
    request<{
      valid: boolean;
      metadata: Record<string, unknown>;
      branches: Array<{ name: string; commit_sha: string }>;
      commits: Array<{ sha: string; short_sha: string; message: string; author: string; date: string }>;
      pull_requests: Array<{ number: number; title: string; base_ref: string; head_ref: string }>;
    }>('/repositories/validate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  analyzeGitHub: (payload: {
    url: string;
    project_name?: string;
    branch?: string;
    commit_sha?: string;
    pr_number?: number;
    access_token?: string;
    ignored_dirs?: string[];
  }) =>
    request<{ project_id: string; repository_id: string; version_id: string; job: AnalysisJob }>(
      '/repositories/analyze',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),
  getRepoBranches: (repoId: string) =>
    request<{ branches: Array<{ name: string; commit_sha: string }> }>(`/repositories/${repoId}/branches`),
  getRepoCommits: (repoId: string, branch?: string) =>
    request<{ commits: Array<{ sha: string; short_sha: string; message: string; author: string }> }>(
      `/repositories/${repoId}/commits${branch ? `?branch=${encodeURIComponent(branch)}` : ''}`
    ),
  getRepoPulls: (repoId: string) =>
    request<{ pull_requests: Array<{ number: number; title: string; base_ref: string; head_ref: string }> }>(
      `/repositories/${repoId}/pulls`
    ),

  // ZIP Upload with real XHR progress
  uploadZip: (
    formData: FormData,
    onProgress?: (percent: number) => void
  ): Promise<{ upload_id: string; project_id: string; version_id: string; job: AnalysisJob }> =>
    new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', `${API_BASE}/uploads/zip`);
      const token = useAuthStore.getState().token;
      if (token) {
        xhr.setRequestHeader('Authorization', `Bearer ${token}`);
      }
      xhr.upload.onprogress = (evt) => {
        if (evt.lengthComputable && onProgress) {
          onProgress(Math.round((evt.loaded / evt.total) * 100));
        }
      };
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(JSON.parse(xhr.responseText));
        } else {
          let detail = `Upload failed (${xhr.status})`;
          try {
            const err = JSON.parse(xhr.responseText);
            detail = err.detail || detail;
          } catch {
            // ignore
          }
          reject(new ApiError(detail, xhr.status));
        }
      };
      xhr.onerror = () => reject(new ApiError('Network error during ZIP upload.', 0));
      xhr.send(formData);
    }),

  // Jobs
  getJobStatus: (jobId: string) => request<AnalysisJob>(`/analysis/${jobId}/status`),
  cancelJob: (jobId: string) => request<AnalysisJob>(`/analysis/${jobId}/cancel`, { method: 'POST' }),
  retryJob: (jobId: string) => request<AnalysisJob>(`/analysis/${jobId}/retry`, { method: 'POST' }),
  getJobStreamUrl: (jobId: string) => {
    const token = useAuthStore.getState().token || '';
    return `${API_BASE}/analysis/${jobId}/stream?token=${encodeURIComponent(token)}`;
  },

  // Changes & Impact
  compareChanges: (payload: {
    project_id: string;
    compare_mode: string;
    title?: string;
    base_version_id?: string;
    head_version_id?: string;
    base_ref?: string;
    head_ref?: string;
    pr_number?: number;
    manual_files?: string[];
    unified_diff?: string;
  }) =>
    request<ChangeAnalysisDetail>('/changes/compare', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  listProjectChanges: (projectId: string) =>
    request<
      Array<{
        id: string;
        project_id: string;
        title: string;
        compare_mode: string;
        base_ref?: string | null;
        head_ref?: string | null;
        impacted_count: number;
        risk_score: number | null;
        risk_category: string | null;
        created_at: string;
      }>
    >(`/changes/project/${projectId}`),
  getChangeDetail: (changeId: string) => request<ChangeAnalysisDetail>(`/changes/${changeId}`),
  compareHistoricalChanges: (baseChangeId: string, headChangeId: string) =>
    request<{
      base_change: { id: string; title: string; risk_score: number; risk_category: string; impacted_count: number };
      head_change: { id: string; title: string; risk_score: number; risk_category: string; impacted_count: number };
      risk_score_delta: number;
      new_impacted_components: string[];
      resolved_impacted_components: string[];
    }>(`/changes/${baseChangeId}/compare/${headChangeId}`),

  // Testing
  executeTests: (changeId: string) =>
    request<{ change_id: string; results: Array<{ status: string; stderr: string; stdout: string; sandbox_mode: string }> }>(
      '/tests/execute',
      { method: 'POST', body: JSON.stringify({ change_id: changeId }) }
    ),

  // AI
  explainProject: (payload: { project_id: string; change_id?: string; query_type: string }) =>
    request<AIExplanationItem>('/ai/explain', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  chatProject: (payload: { project_id: string; change_id?: string; question: string }) =>
    request<AIExplanationItem>('/ai/chat', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getAiHistory: (projectId: string) => request<AIExplanationItem[]>(`/ai/history/${projectId}`),

  // Reports
  listReports: (projectId?: string) =>
    request<ReportItem[]>(`/reports${projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''}`),
  exportReportBlob: async (reportId: string, format: 'json' | 'csv' | 'pdf') => {
    const token = useAuthStore.getState().token;
    const resp = await fetch(`${API_BASE}/reports/${reportId}/export?format=${format}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!resp.ok) throw new ApiError('Failed to export report', resp.status);
    return resp.blob();
  },
};
