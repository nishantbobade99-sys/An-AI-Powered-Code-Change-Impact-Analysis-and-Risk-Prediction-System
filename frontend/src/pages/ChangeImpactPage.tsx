import React, { useEffect, useState } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  GitCompare,
  Play,
  ShieldAlert,
  Sparkles,
  TestTube2,
} from 'lucide-react';
import { api } from '../services/api';
import { DiffViewer } from '../components/diff/DiffViewer';
import { Badge, Button, Card, Input, LoadingSpinner, RiskBadge } from '../components/ui/Primitives';

export function ChangeImpactPage() {
  const { projectId = '' } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const activeChangeId = searchParams.get('changeId') || '';

  const [compareMode, setCompareMode] = useState<string>('zip_snapshots');
  const [baseVersionId, setBaseVersionId] = useState('');
  const [headVersionId, setHeadVersionId] = useState('');
  const [baseRef, setBaseRef] = useState('');
  const [headRef, setHeadRef] = useState('');
  const [prNumber, setPrNumber] = useState('');
  const [manualFiles, setManualFiles] = useState<string[]>([]);
  const [unifiedDiff, setUnifiedDiff] = useState('');
  const [running, setRunning] = useState(false);
  const [err, setErr] = useState('');
  const [execResults, setExecResults] = useState<
    Array<{ status: string; stderr: string; stdout: string; sandbox_mode: string }> | null
  >(null);

  const { data: overview } = useQuery({
    queryKey: ['project-overview', projectId],
    queryFn: () => api.getProjectOverview(projectId),
    enabled: Boolean(projectId),
  });

  const { data: projectFiles } = useQuery({
    queryKey: ['project-files', projectId],
    queryFn: () => api.getProjectFiles(projectId),
    enabled: Boolean(projectId),
  });

  const { data: changesList } = useQuery({
    queryKey: ['project-changes', projectId],
    queryFn: () => api.listProjectChanges(projectId),
    enabled: Boolean(projectId),
  });

  const { data: detail, isLoading: detailLoading } = useQuery({
    queryKey: ['change-detail', activeChangeId],
    queryFn: () => api.getChangeDetail(activeChangeId),
    enabled: Boolean(activeChangeId),
  });

  useEffect(() => {
    if (!activeChangeId && changesList && changesList.length > 0) {
      setSearchParams({ changeId: changesList[0].id }, { replace: true });
    }
  }, [activeChangeId, changesList, setSearchParams]);

  useEffect(() => {
    if (overview) {
      if (overview.project.source_type === 'github') {
        setCompareMode('github_branches');
      } else if (overview.versions.length >= 2) {
        setCompareMode('zip_snapshots');
        setBaseVersionId(overview.versions[1].id);
        setHeadVersionId(overview.versions[0].id);
      } else {
        setCompareMode('manual_files');
      }
    }
  }, [overview?.project.id]);

  const handleRunCompare = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr('');
    setRunning(true);
    setExecResults(null);
    try {
      const res = await api.compareChanges({
        project_id: projectId,
        compare_mode: compareMode,
        base_version_id: compareMode === 'zip_snapshots' ? baseVersionId : undefined,
        head_version_id: compareMode === 'zip_snapshots' ? headVersionId : undefined,
        base_ref: compareMode === 'github_branches' || compareMode === 'github_commits' ? baseRef : undefined,
        head_ref: compareMode === 'github_branches' || compareMode === 'github_commits' ? headRef : undefined,
        pr_number: compareMode === 'github_pr' && prNumber ? Number(prNumber) : undefined,
        manual_files: compareMode === 'manual_files' ? manualFiles : undefined,
        unified_diff: compareMode === 'unified_diff' ? unifiedDiff : undefined,
      });
      await queryClient.invalidateQueries({ queryKey: ['project-changes', projectId] });
      setSearchParams({ changeId: res.id });
    } catch (error) {
      setErr(error instanceof Error ? error.message : 'Comparison failed');
    } finally {
      setRunning(false);
    }
  };

  const handleRunTests = async () => {
    if (!detail) return;
    const res = await api.executeTests(detail.id);
    setExecResults(res.results);
  };

  const ra = detail?.risk_assessment;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900 dark:text-white">
            Change Impact & Risk Analysis
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Compare versions, commits, PRs, or diffs to trace downstream & upstream impact and calculate explainable risk.
          </p>
        </div>

        {changesList && changesList.length > 0 && (
          <select
            value={activeChangeId}
            onChange={(e) => setSearchParams({ changeId: e.target.value })}
            className="rounded-md border border-slate-300 bg-white px-3 py-2 text-xs dark:border-navy-700 dark:bg-navy-900 dark:text-slate-100"
          >
            {changesList.map((c) => (
              <option key={c.id} value={c.id}>
                {c.title} ({c.risk_category?.toUpperCase()} {c.risk_score})
              </option>
            ))}
          </select>
        )}
      </div>

      {/* Comparison Runner */}
      <Card className="p-5">
        <form onSubmit={handleRunCompare} className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-white">Run New Change Comparison</h2>
            <select
              value={compareMode}
              onChange={(e) => setCompareMode(e.target.value)}
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs dark:border-navy-700 dark:bg-navy-900 dark:text-slate-100"
            >
              <option value="zip_snapshots">Two ZIP Snapshots</option>
              <option value="github_branches">GitHub Branch vs Branch</option>
              <option value="github_commits">GitHub Commit vs Commit</option>
              <option value="github_pr">GitHub Pull Request</option>
              <option value="manual_files">Manual Changed File Selection</option>
              <option value="unified_diff">Paste Unified Diff / Patch</option>
            </select>
          </div>

          {err && (
            <div className="rounded-md border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-400">
              {err}
            </div>
          )}

          {compareMode === 'zip_snapshots' && (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs text-slate-400">Base Snapshot (Older)</label>
                <select
                  value={baseVersionId}
                  onChange={(e) => setBaseVersionId(e.target.value)}
                  className="w-full rounded-md border border-navy-700 bg-navy-900 px-3 py-2 text-xs text-slate-100"
                >
                  <option value="">Select base version...</option>
                  {overview?.versions.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.version_label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-400">Head Snapshot (Newer)</label>
                <select
                  value={headVersionId}
                  onChange={(e) => setHeadVersionId(e.target.value)}
                  className="w-full rounded-md border border-navy-700 bg-navy-900 px-3 py-2 text-xs text-slate-100"
                >
                  <option value="">Select head version...</option>
                  {overview?.versions.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.version_label}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          )}

          {(compareMode === 'github_branches' || compareMode === 'github_commits') && (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Input
                placeholder={compareMode === 'github_branches' ? 'Base branch (e.g., main)' : 'Base commit SHA'}
                value={baseRef}
                onChange={(e) => setBaseRef(e.target.value)}
                required
              />
              <Input
                placeholder={compareMode === 'github_branches' ? 'Head branch (e.g., feature/auth)' : 'Head commit SHA'}
                value={headRef}
                onChange={(e) => setHeadRef(e.target.value)}
                required
              />
            </div>
          )}

          {compareMode === 'github_pr' && (
            <Input
              type="number"
              min={1}
              placeholder="Pull Request number (e.g., 42)"
              value={prNumber}
              onChange={(e) => setPrNumber(e.target.value)}
              required
            />
          )}

          {compareMode === 'manual_files' && (
            <div className="max-h-40 overflow-y-auto rounded-md border border-slate-200 p-2 dark:border-navy-700 space-y-1">
              {projectFiles?.map((f) => (
                <label key={f.id} className="flex items-center gap-2 text-xs font-mono cursor-pointer">
                  <input
                    type="checkbox"
                    checked={manualFiles.includes(f.file_path)}
                    onChange={(e) => {
                      setManualFiles((prev) =>
                        e.target.checked ? [...prev, f.file_path] : prev.filter((x) => x !== f.file_path)
                      );
                    }}
                  />
                  <span>{f.file_path}</span>
                </label>
              ))}
            </div>
          )}

          {compareMode === 'unified_diff' && (
            <textarea
              rows={5}
              placeholder="Paste git diff / unified patch (--- a/file.py ... +++ b/file.py ...)"
              value={unifiedDiff}
              onChange={(e) => setUnifiedDiff(e.target.value)}
              className="w-full rounded-md border border-slate-300 bg-white p-2.5 font-mono text-xs dark:border-navy-700 dark:bg-navy-900 dark:text-slate-100"
            />
          )}

          <Button type="submit" loading={running}>
            <GitCompare className="h-4 w-4" />
            Predict Impact & Calculate Risk
          </Button>
        </form>
      </Card>

      {/* Impact Report Output */}
      {detailLoading ? (
        <LoadingSpinner label="Loading impact report..." />
      ) : detail ? (
        <div className="space-y-6">
          {/* Risk Header Card */}
          {ra && (
            <Card className="p-6 space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                  <div className="flex items-center gap-2.5">
                    <ShieldAlert className="h-5 w-5 text-blue-500" />
                    <h2 className="text-base font-semibold text-slate-900 dark:text-white">
                      {detail.title}
                    </h2>
                    <RiskBadge category={ra.risk_category} score={ra.overall_score} />
                  </div>
                  <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{ra.summary}</p>
                </div>
                <div className="text-right">
                  <div className="text-3xl font-bold tracking-tight text-slate-900 dark:text-white">
                    {ra.overall_score}
                    <span className="text-sm font-normal text-slate-400">/100</span>
                  </div>
                  <div className="text-[11px] font-mono text-slate-400">{ra.model_type}</div>
                </div>
              </div>

              {/* Risk Factor Breakdown */}
              <div className="space-y-3">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Explainable Risk Factors
                </h3>
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  {ra.factors.map((f) => (
                    <div
                      key={f.factor_key}
                      className="rounded-md border border-slate-200 p-3 dark:border-navy-800 dark:bg-navy-900/50"
                    >
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-medium text-slate-900 dark:text-slate-100">
                          {f.factor_name}
                        </span>
                        <div className="flex items-center gap-1.5">
                          <Badge tone={f.basis === 'measured_fact' ? 'success' : 'violet'}>
                            {f.basis === 'measured_fact' ? 'Measured' : 'Heuristic'}
                          </Badge>
                          <span className="font-mono font-semibold text-blue-400">
                            +{f.weighted_contribution}
                          </span>
                        </div>
                      </div>
                      <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-navy-800">
                        <div
                          className="h-full bg-blue-500"
                          style={{ width: `${Math.min(100, f.normalized_score)}%` }}
                        />
                      </div>
                      <p className="mt-1.5 text-[11px] text-slate-500 dark:text-slate-400">
                        {f.explanation} (score {f.normalized_score}/100 × weight {f.weight})
                      </p>
                    </div>
                  ))}
                </div>
              </div>

              {/* Facts vs Heuristics + Actions */}
              <div className="grid grid-cols-1 gap-4 border-t border-slate-200 pt-4 dark:border-navy-800 md:grid-cols-2">
                <div>
                  <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Recommended Actions
                  </h4>
                  <ul className="space-y-1.5 text-xs text-slate-700 dark:text-slate-300">
                    {ra.recommended_actions.map((act, i) => (
                      <li key={i} className="flex items-start gap-2">
                        <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500 shrink-0 mt-0.5" />
                        <span>{act}</span>
                      </li>
                    ))}
                  </ul>
                </div>
                <div>
                  <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Measured Facts vs. Heuristics
                  </h4>
                  <ul className="space-y-1 text-[11px] text-slate-400">
                    {ra.facts_vs_heuristics.measured_facts.map((m, i) => (
                      <li key={i}>• [Fact] {m}</li>
                    ))}
                    {ra.facts_vs_heuristics.ai_interpretations.map((a, i) => (
                      <li key={i}>• [Model Note] {a}</li>
                    ))}
                  </ul>
                </div>
              </div>
            </Card>
          )}

          {/* Impacted Components */}
          <Card className="p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
                Potentially Impacted Components ({detail.impacted_components.length})
              </h3>
              <div className="flex gap-2 text-xs">
                <Badge tone="warning">
                  Direct: {detail.impacted_components.filter((i) => i.impact_level === 'direct').length}
                </Badge>
                <Badge tone="blue">
                  Indirect: {detail.impacted_components.filter((i) => i.impact_level === 'indirect').length}
                </Badge>
              </div>
            </div>

            {detail.impacted_components.length === 0 ? (
              <p className="text-xs text-slate-500">
                No downstream or upstream dependent components detected in the static graph for this change.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 text-[11px] uppercase text-slate-400 dark:border-navy-800">
                    <tr>
                      <th className="py-2 pr-3">Component</th>
                      <th className="py-2 pr-3">Level</th>
                      <th className="py-2 pr-3">Category</th>
                      <th className="py-2 pr-3">Dist / Dir</th>
                      <th className="py-2 pr-3">Criticality</th>
                      <th className="py-2">Evidence & Explanation</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200 dark:divide-navy-800">
                    {detail.impacted_components.map((ic) => (
                      <tr key={ic.id}>
                        <td className="py-2.5 pr-3 align-top">
                          <div className="font-mono font-medium text-slate-900 dark:text-slate-100">
                            {ic.component_name}
                          </div>
                          <div className="font-mono text-[10px] text-slate-400">{ic.file_path}</div>
                        </td>
                        <td className="py-2.5 pr-3 align-top">
                          <Badge tone={ic.impact_level === 'direct' ? 'warning' : 'blue'}>
                            {ic.impact_level}
                          </Badge>
                        </td>
                        <td className="py-2.5 pr-3 align-top text-slate-400">{ic.impact_category}</td>
                        <td className="py-2.5 pr-3 align-top font-mono text-slate-300">
                          d={ic.distance} ({ic.relationship_type})
                        </td>
                        <td className="py-2.5 pr-3 align-top">
                          <RiskBadge category={ic.criticality} />
                        </td>
                        <td className="py-2.5 align-top text-slate-400 max-w-md">{ic.explanation}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          {/* Test Recommendations & Coverage Gaps */}
          <Card className="p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <TestTube2 className="h-4 w-4 text-emerald-400" />
                <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
                  Test Recommendations & Suggestions ({detail.test_recommendations.length})
                </h3>
              </div>
              <Button size="sm" variant="secondary" onClick={handleRunTests}>
                <Play className="h-3.5 w-3.5" />
                Execute in Isolated Sandbox
              </Button>
            </div>

            {execResults && (
              <div className="rounded-md border border-amber-500/30 bg-amber-500/5 p-3 text-xs text-amber-300 space-y-1">
                {execResults.map((r, i) => (
                  <div key={i}>
                    <strong>Status: {r.status.toUpperCase()}</strong> ({r.sandbox_mode}) — {r.stderr || r.stdout}
                  </div>
                ))}
              </div>
            )}

            <div className="space-y-2.5">
              {detail.test_recommendations.map((tr) => (
                <div
                  key={tr.id}
                  className="rounded-md border border-slate-200 p-3 dark:border-navy-800 dark:bg-navy-900/40"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      {tr.is_ai_suggested && <Sparkles className="h-3.5 w-3.5 text-violet-400" />}
                      <span className="font-mono text-xs font-semibold text-slate-900 dark:text-white">
                        {tr.test_name}
                      </span>
                      <Badge tone={tr.is_ai_suggested ? 'violet' : tr.mapping_type === 'confirmed' ? 'success' : 'blue'}>
                        {tr.is_ai_suggested ? 'Suggested Scenario' : tr.mapping_type}
                      </Badge>
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge tone={tr.priority === 'critical' || tr.priority === 'high' ? 'warning' : 'neutral'}>
                        {tr.priority.toUpperCase()}
                      </Badge>
                      <span className="font-mono text-[11px] text-slate-400">{tr.framework}</span>
                    </div>
                  </div>
                  <div className="mt-1 font-mono text-[11px] text-slate-400">{tr.test_file_path}</div>
                  <p className="mt-1 text-xs text-slate-300">{tr.reason}</p>
                  {tr.suggested_scenario && (
                    <div className="mt-2 rounded bg-navy-950 p-2 text-[11px] text-slate-300 space-y-1">
                      <div><strong>Expected:</strong> {tr.suggested_scenario.expected_outcome}</div>
                      <div><strong>Edge cases:</strong> {tr.suggested_scenario.edge_cases.join(' · ')}</div>
                      <div className="text-amber-400">{tr.suggested_scenario.disclaimer}</div>
                    </div>
                  )}
                </div>
              ))}
            </div>

            {detail.coverage_gaps.length > 0 && (
              <div className="border-t border-navy-800 pt-3">
                <h4 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-amber-400">
                  <AlertTriangle className="h-3.5 w-3.5" />
                  Coverage Gaps Identified ({detail.coverage_gaps.length})
                </h4>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {detail.coverage_gaps.map((gap) => (
                    <div key={gap.symbol_uid} className="rounded border border-amber-500/20 bg-amber-500/5 p-2 text-xs">
                      <div className="font-mono font-medium text-amber-300">{gap.component_name}</div>
                      <div className="text-[11px] text-slate-400">{gap.file_path} — {gap.reason}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </Card>

          {/* Changed Files & Diff Viewer */}
          <Card className="p-5 space-y-4">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
              Changed Files & Side-by-Side Diff ({detail.changed_files.length})
            </h3>
            <DiffViewer files={detail.changed_files} />
          </Card>
        </div>
      ) : null}
    </div>
  );
}
