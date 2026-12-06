import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Download, FileText, GitCompare, Trash2 } from 'lucide-react';
import { api } from '../services/api';
import { Badge, Button, Card, LoadingSpinner, RiskBadge } from '../components/ui/Primitives';

export function HistoryReportsPage() {
  const queryClient = useQueryClient();
  const [selectedProjectId, setSelectedProjectId] = useState('');
  const [baseChangeId, setBaseChangeId] = useState('');
  const [headChangeId, setHeadChangeId] = useState('');
  const [histComparison, setHistComparison] = useState<{
    base_change: { id: string; title: string; risk_score: number; risk_category: string; impacted_count: number };
    head_change: { id: string; title: string; risk_score: number; risk_category: string; impacted_count: number };
    risk_score_delta: number;
    new_impacted_components: string[];
    resolved_impacted_components: string[];
  } | null>(null);

  const { data: projects, isLoading: loadingProjects } = useQuery({
    queryKey: ['projects'],
    queryFn: api.listProjects,
  });

  const { data: reports, isLoading: loadingReports } = useQuery({
    queryKey: ['reports', selectedProjectId],
    queryFn: () => api.listReports(selectedProjectId || undefined),
  });

  const { data: projectChanges } = useQuery({
    queryKey: ['project-changes-hist', selectedProjectId],
    queryFn: () => api.listProjectChanges(selectedProjectId),
    enabled: Boolean(selectedProjectId),
  });

  const handleDeleteProject = async (pid: string, name: string) => {
    if (!window.confirm(`Delete project "${name}" and all its analysis data?`)) return;
    await api.deleteProject(pid);
    await queryClient.invalidateQueries({ queryKey: ['projects'] });
    await queryClient.invalidateQueries({ queryKey: ['reports'] });
    await queryClient.invalidateQueries({ queryKey: ['dashboard'] });
  };

  const handleDownload = async (reportId: string, format: 'json' | 'csv' | 'pdf') => {
    const blob = await api.exportReportBlob(reportId, format);
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `impactiq-report-${reportId.slice(0, 8)}.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleCompareHistorical = async () => {
    if (!baseChangeId || !headChangeId) return;
    const res = await api.compareHistoricalChanges(baseChangeId, headChangeId);
    setHistComparison(res);
  };

  if (loadingProjects || loadingReports) {
    return <LoadingSpinner label="Loading analysis history & reports..." />;
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900 dark:text-white">
          Analysis History & Exportable Reports
        </h1>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Track historical analyses, compare risk trends over time, and export JSON, CSV, or PDF engineering reports.
        </p>
      </div>

      {/* Projects Inventory */}
      <Card className="p-5">
        <h2 className="mb-3 text-sm font-semibold text-slate-900 dark:text-white">
          Analyzed Projects ({projects?.length || 0})
        </h2>
        {!projects || projects.length === 0 ? (
          <p className="text-xs text-slate-500">No projects stored yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-[11px] uppercase text-slate-400 dark:border-navy-800">
                <tr>
                  <th className="py-2 pr-3">Project</th>
                  <th className="py-2 pr-3">Source</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Updated</th>
                  <th className="py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-navy-800">
                {projects.map((p) => (
                  <tr key={p.id}>
                    <td className="py-2.5 pr-3 font-medium">
                      <Link to={`/projects/${p.id}`} className="text-blue-500 hover:underline">
                        {p.name}
                      </Link>
                    </td>
                    <td className="py-2.5 pr-3">
                      <Badge tone={p.source_type === 'github' ? 'blue' : 'violet'}>
                        {p.source_type.toUpperCase()}
                      </Badge>
                    </td>
                    <td className="py-2.5 pr-3">
                      <Badge tone={p.status === 'analyzed' ? 'success' : 'warning'}>{p.status}</Badge>
                    </td>
                    <td className="py-2.5 pr-3 text-slate-400">
                      {new Date(p.updated_at).toLocaleString()}
                    </td>
                    <td className="py-2.5 text-right">
                      <div className="inline-flex gap-2">
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => setSelectedProjectId(p.id)}
                        >
                          Filter History
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => handleDeleteProject(p.id, p.name)}
                        >
                          <Trash2 className="h-3.5 w-3.5 text-red-400" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Historical Risk Comparison */}
      <Card className="p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <GitCompare className="h-4 w-4 text-blue-400" />
            <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
              Historical Change Comparison
            </h2>
          </div>
          <select
            value={selectedProjectId}
            onChange={(e) => {
              setSelectedProjectId(e.target.value);
              setBaseChangeId('');
              setHeadChangeId('');
              setHistComparison(null);
            }}
            className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs dark:border-navy-700 dark:bg-navy-900 dark:text-slate-100"
          >
            <option value="">Select a project to compare change history...</option>
            {projects?.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </div>

        {selectedProjectId && projectChanges && projectChanges.length >= 2 ? (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <select
              value={baseChangeId}
              onChange={(e) => setBaseChangeId(e.target.value)}
              className="rounded-md border border-navy-700 bg-navy-900 px-3 py-2 text-xs text-slate-100"
            >
              <option value="">Baseline change analysis...</option>
              {projectChanges.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.title} (Risk: {c.risk_score})
                </option>
              ))}
            </select>
            <select
              value={headChangeId}
              onChange={(e) => setHeadChangeId(e.target.value)}
              className="rounded-md border border-navy-700 bg-navy-900 px-3 py-2 text-xs text-slate-100"
            >
              <option value="">Later change analysis...</option>
              {projectChanges.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.title} (Risk: {c.risk_score})
                </option>
              ))}
            </select>
            <Button onClick={handleCompareHistorical} disabled={!baseChangeId || !headChangeId}>
              Compare Risk Delta
            </Button>
          </div>
        ) : (
          <p className="text-xs text-slate-500">
            Select a project with at least two change analyses to compare risk score and blast-radius evolution.
          </p>
        )}

        {histComparison && (
          <div className="rounded-md border border-navy-700 bg-navy-900/60 p-4 text-xs space-y-2">
            <div className="flex flex-wrap items-center gap-4">
              <div>
                Baseline: <RiskBadge category={histComparison.base_change.risk_category} score={histComparison.base_change.risk_score} />
              </div>
              <div>
                Current: <RiskBadge category={histComparison.head_change.risk_category} score={histComparison.head_change.risk_score} />
              </div>
              <Badge tone={histComparison.risk_score_delta > 0 ? 'warning' : 'success'}>
                Risk Delta: {histComparison.risk_score_delta > 0 ? '+' : ''}
                {histComparison.risk_score_delta}
              </Badge>
            </div>
            <div className="text-slate-300">
              <strong>Newly Impacted:</strong>{' '}
              {histComparison.new_impacted_components.join(', ') || 'None'}
            </div>
            <div className="text-slate-400">
              <strong>Resolved Impacts:</strong>{' '}
              {histComparison.resolved_impacted_components.join(', ') || 'None'}
            </div>
          </div>
        )}
      </Card>

      {/* Reports List */}
      <Card className="p-5 space-y-4">
        <div className="flex items-center gap-2">
          <FileText className="h-4 w-4 text-violet-400" />
          <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
            Generated Analysis Reports ({reports?.length || 0})
          </h2>
        </div>

        {!reports || reports.length === 0 ? (
          <p className="text-xs text-slate-500">No reports available yet.</p>
        ) : (
          <div className="divide-y divide-slate-200 dark:divide-navy-800">
            {reports.map((r) => (
              <div key={r.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div className="min-w-0">
                  <div className="text-sm font-medium text-slate-900 dark:text-slate-100">{r.title}</div>
                  <div className="mt-0.5 flex items-center gap-2 text-xs text-slate-500">
                    <Badge tone={r.report_type === 'change_impact' ? 'blue' : 'violet'}>
                      {r.report_type}
                    </Badge>
                    <span>{new Date(r.created_at).toLocaleString()}</span>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Button size="sm" variant="secondary" onClick={() => handleDownload(r.id, 'json')}>
                    <Download className="h-3.5 w-3.5" />
                    JSON
                  </Button>
                  <Button size="sm" variant="secondary" onClick={() => handleDownload(r.id, 'csv')}>
                    <Download className="h-3.5 w-3.5" />
                    CSV
                  </Button>
                  <Button size="sm" onClick={() => handleDownload(r.id, 'pdf')}>
                    <Download className="h-3.5 w-3.5" />
                    PDF
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
