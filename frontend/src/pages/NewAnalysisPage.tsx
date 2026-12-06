import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  CheckCircle2,
  FileArchive,
  GitBranch,
  Github,
  Loader2,
  RotateCcw,
  ShieldCheck,
  UploadCloud,
  XCircle,
} from 'lucide-react';
import { api } from '../services/api';
import type { AnalysisJob } from '../types/api';
import { Badge, Button, Card, Input } from '../components/ui/Primitives';

const EXPECTED_STAGES = [
  'Receiving project',
  'Extracting files',
  'Scanning project',
  'Parsing code',
  'Building dependency graph',
  'Discovering tests',
  'Generating project report',
  'Completed',
];

export function NewAnalysisPage() {
  const navigate = useNavigate();
  const [tab, setTab] = useState<'github' | 'zip'>('github');

  // GitHub state
  const [ghUrl, setGhUrl] = useState('');
  const [ghProjectName, setGhProjectName] = useState('');
  const [ghToken, setGhToken] = useState('');
  const [ghMeta, setGhMeta] = useState<{
    metadata: Record<string, unknown>;
    branches: Array<{ name: string; commit_sha: string }>;
    commits: Array<{ sha: string; short_sha: string; message: string }>;
    pull_requests: Array<{ number: number; title: string; base_ref: string; head_ref: string }>;
  } | null>(null);
  const [selectedBranch, setSelectedBranch] = useState('');
  const [selectedCommit, setSelectedCommit] = useState('');
  const [selectedPr, setSelectedPr] = useState('');
  const [validatingGh, setValidatingGh] = useState(false);

  // ZIP state
  const [zipFile, setZipFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [zipProjectName, setZipProjectName] = useState('');
  const [targetProjectId, setTargetProjectId] = useState('');
  const [versionLabel, setVersionLabel] = useState('');
  const [ignoredDirsInput, setIgnoredDirsInput] = useState(
    '.git, node_modules, venv, .venv, __pycache__, dist, build, coverage, .next, vendor, target'
  );
  const [uploadPercent, setUploadPercent] = useState(0);

  // Shared job tracking state
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [activeJob, setActiveJob] = useState<AnalysisJob | null>(null);

  const { data: existingProjects } = useQuery({
    queryKey: ['projects-list'],
    queryFn: api.listProjects,
  });

  // Live SSE + fallback polling for active background job
  useEffect(() => {
    if (!activeJob || ['completed', 'failed', 'cancelled'].includes(activeJob.status)) {
      return;
    }
    const streamUrl = api.getJobStreamUrl(activeJob.id);
    const es = new EventSource(streamUrl);

    es.onmessage = (evt) => {
      try {
        const update = JSON.parse(evt.data);
        setActiveJob((prev) => (prev ? { ...prev, ...update } : prev));
      } catch {
        // ignore
      }
    };

    const poll = setInterval(async () => {
      try {
        const fresh = await api.getJobStatus(activeJob.id);
        setActiveJob(fresh);
        if (['completed', 'failed', 'cancelled'].includes(fresh.status)) {
          clearInterval(poll);
          es.close();
        }
      } catch {
        // ignore transient errors
      }
    }, 1500);

    return () => {
      clearInterval(poll);
      es.close();
    };
  }, [activeJob?.id, activeJob?.status]);

  const handleValidateGitHub = async () => {
    setError('');
    setValidatingGh(true);
    setGhMeta(null);
    try {
      const res = await api.validateGitHub({
        url: ghUrl.trim(),
        ...(ghToken.trim() ? { access_token: ghToken.trim() } : {}),
      });
      setGhMeta(res);
      setSelectedBranch(String(res.metadata.default_branch || ''));
      if (!ghProjectName) {
        setGhProjectName(String(res.metadata.full_name || ''));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'GitHub validation failed');
    } finally {
      setValidatingGh(false);
    }
  };

  const handleAnalyzeGitHub = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      const res = await api.analyzeGitHub({
        url: ghUrl.trim(),
        project_name: ghProjectName.trim() || undefined,
        branch: selectedBranch || undefined,
        commit_sha: selectedCommit || undefined,
        pr_number: selectedPr ? Number(selectedPr) : undefined,
        access_token: ghToken.trim() || undefined,
        ignored_dirs: ignoredDirsInput
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
      });
      setActiveJob(res.job);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start GitHub analysis');
    } finally {
      setSubmitting(false);
    }
  };

  const handleAnalyzeZip = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!zipFile) {
      setError('Please select a .zip archive.');
      return;
    }
    setError('');
    setSubmitting(true);
    setUploadPercent(0);
    try {
      const fd = new FormData();
      fd.append('file', zipFile);
      if (targetProjectId) {
        fd.append('project_id', targetProjectId);
      } else if (zipProjectName.trim()) {
        fd.append('project_name', zipProjectName.trim());
      }
      if (versionLabel.trim()) fd.append('version_label', versionLabel.trim());
      fd.append('ignored_dirs', ignoredDirsInput);

      const res = await api.uploadZip(fd, (pct) => setUploadPercent(pct));
      setActiveJob(res.job);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'ZIP upload failed');
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancelJob = async () => {
    if (!activeJob) return;
    const updated = await api.cancelJob(activeJob.id);
    setActiveJob(updated);
  };

  const handleRetryJob = async () => {
    if (!activeJob) return;
    const retried = await api.retryJob(activeJob.id);
    setActiveJob(retried);
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900 dark:text-white">Analyze Software Project</h1>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Submit a GitHub repository or upload a ZIP snapshot. ImpactIQ extracts AST symbols, dependency graphs, and test mappings safely without executing uploaded code.
        </p>
      </div>

      {/* Mode Tabs */}
      <div className="flex gap-2 border-b border-slate-200 dark:border-navy-800 pb-3">
        <button
          type="button"
          onClick={() => setTab('github')}
          className={`inline-flex items-center gap-2 rounded-md px-4 py-2 text-sm font-medium transition-colors ${
            tab === 'github'
              ? 'bg-blue-600 text-white'
              : 'bg-slate-100 text-slate-700 hover:bg-slate-200 dark:bg-navy-850 dark:text-slate-300 dark:hover:bg-navy-800'
          }`}
        >
          <Github className="h-4 w-4" />
          GitHub Repository
        </button>
        <button
          type="button"
          onClick={() => setTab('zip')}
          className={`inline-flex items-center gap-2 rounded-md px-4 py-2 text-sm font-medium transition-colors ${
            tab === 'zip'
              ? 'bg-blue-600 text-white'
              : 'bg-slate-100 text-slate-700 hover:bg-slate-200 dark:bg-navy-850 dark:text-slate-300 dark:hover:bg-navy-800'
          }`}
        >
          <FileArchive className="h-4 w-4" />
          Upload ZIP Snapshot
        </button>
      </div>

      {error && (
        <div className="rounded-md border border-red-500/30 bg-red-500/10 px-4 py-3 text-xs text-red-400">
          {error}
        </div>
      )}

      {tab === 'github' ? (
        <Card className="p-6">
          <form onSubmit={handleAnalyzeGitHub} className="space-y-4">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700 dark:text-slate-300">
                GitHub Repository URL
              </label>
              <div className="flex gap-2">
                <Input
                  required
                  placeholder="https://github.com/owner/repository"
                  value={ghUrl}
                  onChange={(e) => setGhUrl(e.target.value)}
                />
                <Button
                  type="button"
                  variant="secondary"
                  loading={validatingGh}
                  onClick={handleValidateGitHub}
                >
                  Validate
                </Button>
              </div>
              <p className="mt-1 text-[11px] text-slate-400">
                SSRF-hardened: only HTTPS github.com repository URLs are accepted.
              </p>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700 dark:text-slate-300">
                  Project Display Name (optional)
                </label>
                <Input
                  placeholder="Auto-detected from repository"
                  value={ghProjectName}
                  onChange={(e) => setGhProjectName(e.target.value)}
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700 dark:text-slate-300">
                  Fine-Grained Access Token (optional, for private repos)
                </label>
                <Input
                  type="password"
                  placeholder="Uses saved profile token if blank"
                  value={ghToken}
                  onChange={(e) => setGhToken(e.target.value)}
                />
              </div>
            </div>

            {ghMeta && (
              <div className="rounded-md border border-emerald-500/30 bg-emerald-500/5 p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-xs font-semibold text-emerald-400">
                    <ShieldCheck className="h-4 w-4" />
                    <span>Validated: {String(ghMeta.metadata.full_name)}</span>
                  </div>
                  <div className="flex gap-2">
                    <Badge tone="blue">{String(ghMeta.metadata.language || 'Mixed')}</Badge>
                    <Badge tone={ghMeta.metadata.is_private ? 'warning' : 'success'}>
                      {ghMeta.metadata.is_private ? 'Private' : 'Public'}
                    </Badge>
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-slate-400">Branch</label>
                    <select
                      value={selectedBranch}
                      onChange={(e) => {
                        setSelectedBranch(e.target.value);
                        setSelectedCommit('');
                        setSelectedPr('');
                      }}
                      className="w-full rounded-md border border-navy-700 bg-navy-900 px-2.5 py-2 text-xs text-slate-100"
                    >
                      {ghMeta.branches.map((b) => (
                        <option key={b.name} value={b.name}>
                          {b.name}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-slate-400">
                      Specific Commit (optional)
                    </label>
                    <select
                      value={selectedCommit}
                      onChange={(e) => {
                        setSelectedCommit(e.target.value);
                        setSelectedPr('');
                      }}
                      className="w-full rounded-md border border-navy-700 bg-navy-900 px-2.5 py-2 text-xs text-slate-100"
                    >
                      <option value="">Latest on branch</option>
                      {ghMeta.commits.map((c) => (
                        <option key={c.sha} value={c.sha}>
                          {c.short_sha} — {c.message.slice(0, 42)}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-slate-400">
                      Open Pull Request (optional)
                    </label>
                    <select
                      value={selectedPr}
                      onChange={(e) => setSelectedPr(e.target.value)}
                      className="w-full rounded-md border border-navy-700 bg-navy-900 px-2.5 py-2 text-xs text-slate-100"
                    >
                      <option value="">None</option>
                      {ghMeta.pull_requests.map((pr) => (
                        <option key={pr.number} value={pr.number}>
                          #{pr.number} {pr.title.slice(0, 36)}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              </div>
            )}

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700 dark:text-slate-300">
                Ignored Directories (comma-separated)
              </label>
              <Input
                value={ignoredDirsInput}
                onChange={(e) => setIgnoredDirsInput(e.target.value)}
              />
            </div>

            <Button type="submit" loading={submitting}>
              <GitBranch className="h-4 w-4" />
              Analyze Repository
            </Button>
          </form>
        </Card>
      ) : (
        <Card className="p-6">
          <form onSubmit={handleAnalyzeZip} className="space-y-4">
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                const dropped = e.dataTransfer.files?.[0];
                if (dropped) setZipFile(dropped);
              }}
              className={`flex flex-col items-center justify-center rounded-lg border-2 border-dashed p-8 text-center transition-colors ${
                dragActive
                  ? 'border-blue-500 bg-blue-500/10'
                  : 'border-slate-300 dark:border-navy-700 hover:border-blue-500/60'
              }`}
            >
              <UploadCloud className="mb-2 h-8 w-8 text-blue-500" />
              <p className="text-sm font-medium text-slate-900 dark:text-slate-100">
                {zipFile ? zipFile.name : 'Drag & drop your project .zip archive here'}
              </p>
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                {zipFile
                  ? `${(zipFile.size / 1024).toFixed(1)} KB selected`
                  : 'Protected against Zip Slip, symlinks, and ZIP bombs (max 50 MB)'}
              </p>
              <label className="mt-3 cursor-pointer rounded-md bg-slate-200 px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-300 dark:bg-navy-800 dark:text-slate-200 dark:hover:bg-navy-700">
                Browse .zip File
                <input
                  type="file"
                  accept=".zip,application/zip"
                  className="hidden"
                  onChange={(e) => setZipFile(e.target.files?.[0] || null)}
                />
              </label>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700 dark:text-slate-300">
                  Attach to Existing Project (optional, for version comparison)
                </label>
                <select
                  value={targetProjectId}
                  onChange={(e) => setTargetProjectId(e.target.value)}
                  className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-navy-700 dark:bg-navy-900 dark:text-slate-100"
                >
                  <option value="">Create new project</option>
                  {existingProjects?.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} ({p.source_type})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700 dark:text-slate-300">
                  {targetProjectId ? 'Snapshot Version Label' : 'New Project Name'}
                </label>
                {targetProjectId ? (
                  <Input
                    placeholder="e.g., v2.0-hotfix"
                    value={versionLabel}
                    onChange={(e) => setVersionLabel(e.target.value)}
                  />
                ) : (
                  <Input
                    placeholder="Auto-detected from ZIP filename"
                    value={zipProjectName}
                    onChange={(e) => setZipProjectName(e.target.value)}
                  />
                )}
              </div>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700 dark:text-slate-300">
                Ignored Directories
              </label>
              <Input
                value={ignoredDirsInput}
                onChange={(e) => setIgnoredDirsInput(e.target.value)}
              />
            </div>

            {submitting && uploadPercent > 0 && (
              <div>
                <div className="mb-1 flex justify-between text-xs text-slate-400">
                  <span>Uploading archive...</span>
                  <span>{uploadPercent}%</span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-navy-800">
                  <div
                    className="h-full bg-blue-500 transition-all"
                    style={{ width: `${uploadPercent}%` }}
                  />
                </div>
              </div>
            )}

            <Button type="submit" loading={submitting}>
              <UploadCloud className="h-4 w-4" />
              Upload & Analyze Project
            </Button>
          </form>
        </Card>
      )}

      {/* Live 8-Stage Background Job Progress */}
      {activeJob && (
        <Card className="p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
                  Analysis Pipeline Status
                </h2>
                <Badge
                  tone={
                    activeJob.status === 'completed'
                      ? 'success'
                      : activeJob.status === 'failed' || activeJob.status === 'cancelled'
                      ? 'critical'
                      : 'blue'
                  }
                >
                  {activeJob.status.toUpperCase()} · {activeJob.progress_percent}%
                </Badge>
              </div>
              <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
                Current stage: <span className="font-mono text-blue-400">{activeJob.current_stage}</span>
              </p>
            </div>
            <div className="flex gap-2">
              {(activeJob.status === 'queued' || activeJob.status === 'running') && (
                <Button variant="secondary" size="sm" onClick={handleCancelJob}>
                  <XCircle className="h-3.5 w-3.5" />
                  Cancel
                </Button>
              )}
              {(activeJob.status === 'failed' || activeJob.status === 'cancelled') && (
                <Button variant="secondary" size="sm" onClick={handleRetryJob}>
                  <RotateCcw className="h-3.5 w-3.5" />
                  Retry
                </Button>
              )}
              {activeJob.status === 'completed' && (
                <Button size="sm" onClick={() => navigate(`/projects/${activeJob.project_id}`)}>
                  Open Project Workspace
                </Button>
              )}
            </div>
          </div>

          <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-navy-800">
            <div
              className={`h-full transition-all duration-300 ${
                activeJob.status === 'failed' ? 'bg-red-500' : 'bg-blue-500'
              }`}
              style={{ width: `${activeJob.progress_percent}%` }}
            />
          </div>

          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {EXPECTED_STAGES.map((stage, idx) => {
              const currentIdx = EXPECTED_STAGES.indexOf(activeJob.current_stage);
              const done = activeJob.status === 'completed' || idx < currentIdx;
              const active = activeJob.status === 'running' && idx === currentIdx;
              return (
                <div
                  key={stage}
                  className={`flex items-center gap-2 rounded-md border px-2.5 py-2 text-xs ${
                    done
                      ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-400'
                      : active
                      ? 'border-blue-500/40 bg-blue-500/10 text-blue-400'
                      : 'border-slate-200 text-slate-400 dark:border-navy-800'
                  }`}
                >
                  {done ? (
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                  ) : active ? (
                    <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" />
                  ) : (
                    <span className="h-2 w-2 rounded-full bg-slate-600 shrink-0" />
                  )}
                  <span className="truncate">{stage}</span>
                </div>
              );
            })}
          </div>

          {activeJob.error_message && (
            <div className="rounded-md border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-400">
              {activeJob.error_message}
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
