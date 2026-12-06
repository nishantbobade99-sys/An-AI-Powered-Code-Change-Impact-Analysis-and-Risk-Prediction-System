import React from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  FileCode2,
  FolderGit2,
  GitBranch,
  Network,
  PlusCircle,
  TestTube2,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../services/api';
import { Badge, Card, EmptyState, LoadingSpinner, RiskBadge } from '../components/ui/Primitives';

const RISK_COLORS: Record<string, string> = {
  Low: '#10b981',
  Medium: '#3b82f6',
  High: '#f59e0b',
  Critical: '#ef4444',
};

export function DashboardPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ['dashboard'],
    queryFn: api.getDashboard,
  });

  if (isLoading) return <LoadingSpinner label="Loading workspace analytics..." />;
  if (error || !data) {
    return (
      <Card className="p-6 text-sm text-red-400">
        Failed to load dashboard metrics: {error instanceof Error ? error.message : 'Unknown error'}
      </Card>
    );
  }

  const statCards = [
    { label: 'Total Projects', value: data.total_projects, sub: `${data.projects_analyzed} analyzed`, icon: FolderGit2, color: 'text-blue-500' },
    { label: 'Files Analyzed', value: data.files_analyzed, sub: 'Parsed & inventoried', icon: FileCode2, color: 'text-violet-500' },
    { label: 'Dependencies Discovered', value: data.dependencies_discovered, sub: 'Graph relationships', icon: Network, color: 'text-emerald-500' },
    { label: 'Change Analyses', value: data.total_change_analyses, sub: `${data.high_risk_changes} high/critical risk`, icon: AlertTriangle, color: 'text-amber-500' },
    { label: 'Test Recommendations', value: data.test_recommendations, sub: 'Targeted validations', icon: TestTube2, color: 'text-blue-400' },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900 dark:text-white">Engineering Overview</h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Real-time codebase metrics, dependency coverage, and regression risk telemetry.
          </p>
        </div>
        <Link
          to="/analyze"
          className="inline-flex items-center gap-2 rounded-md bg-blue-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-blue-500"
        >
          <PlusCircle className="h-4 w-4" />
          New Repository / ZIP Analysis
        </Link>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {statCards.map((kpi) => (
          <Card key={kpi.label} className="p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-slate-500 dark:text-slate-400">{kpi.label}</span>
              <kpi.icon className={`h-4 w-4 ${kpi.color}`} />
            </div>
            <div className="mt-2 text-2xl font-semibold tracking-tight text-slate-900 dark:text-white">
              {kpi.value.toLocaleString()}
            </div>
            <div className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">{kpi.sub}</div>
          </Card>
        ))}
      </div>

      {data.total_projects === 0 ? (
        <EmptyState
          icon={<FolderGit2 className="h-6 w-6" />}
          title="No projects analyzed yet"
          description="Submit a public/private GitHub repository URL or upload a ZIP project archive to extract dependencies, predict impact, and generate risk reports."
          action={
            <Link
              to="/analyze"
              className="inline-flex items-center gap-2 rounded-md bg-blue-600 px-4 py-2 text-xs font-medium text-white hover:bg-blue-500"
            >
              <PlusCircle className="h-4 w-4" />
              Analyze First Project
            </Link>
          }
        />
      ) : (
        <>
          {/* Charts Row */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card className="p-5">
              <div className="mb-4 flex items-center justify-between">
                <div>
                  <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
                    Risk Score Distribution
                  </h2>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Measured change analyses grouped by deterministic risk tier
                  </p>
                </div>
              </div>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.risk_distribution}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1f2c46" vertical={false} />
                    <XAxis dataKey="category" stroke="#94a3b8" fontSize={12} />
                    <YAxis allowDecimals={false} stroke="#94a3b8" fontSize={12} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#101828',
                        borderColor: '#1f2c46',
                        borderRadius: '6px',
                        fontSize: '12px',
                        color: '#f8fafc',
                      }}
                    />
                    <Bar dataKey="count" radius={[4, 4, 0, 0]}>
                      {data.risk_distribution.map((entry) => (
                        <Cell key={entry.category} fill={RISK_COLORS[entry.category] || '#3b82f6'} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card className="p-5">
              <div className="mb-4">
                <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
                  Language Distribution
                </h2>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Source file counts across latest project snapshots
                </p>
              </div>
              <div className="h-56">
                {data.language_distribution.length === 0 ? (
                  <div className="flex h-full items-center justify-center text-xs text-slate-500">
                    No language statistics recorded yet.
                  </div>
                ) : (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.language_distribution} layout="vertical">
                      <CartesianGrid strokeDasharray="3 3" stroke="#1f2c46" horizontal={false} />
                      <XAxis type="number" allowDecimals={false} stroke="#94a3b8" fontSize={12} />
                      <YAxis dataKey="language" type="category" width={90} stroke="#94a3b8" fontSize={12} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#101828',
                          borderColor: '#1f2c46',
                          borderRadius: '6px',
                          fontSize: '12px',
                          color: '#f8fafc',
                        }}
                      />
                      <Bar dataKey="files" fill="#8b5cf6" radius={[0, 4, 4, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </div>
            </Card>
          </div>

          {/* Projects & Recent Changes */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card className="p-5">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-900 dark:text-white">Recent Projects</h2>
                <Link to="/history" className="text-xs text-blue-500 hover:underline">
                  View all
                </Link>
              </div>
              <div className="divide-y divide-slate-200 dark:divide-navy-800">
                {data.recent_projects.map((p) => (
                  <Link
                    key={p.id}
                    to={`/projects/${p.id}`}
                    className="flex items-center justify-between py-3 hover:bg-slate-50 dark:hover:bg-navy-800/50 -mx-2 px-2 rounded"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="truncate text-sm font-medium text-slate-900 dark:text-slate-100">
                          {p.name}
                        </span>
                        <Badge tone={p.source_type === 'github' ? 'blue' : 'violet'}>
                          {p.source_type.toUpperCase()}
                        </Badge>
                      </div>
                      <div className="mt-0.5 flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
                        <GitBranch className="h-3 w-3" />
                        <span>{p.default_branch || 'snapshot'}</span>
                        <span>·</span>
                        <span>{new Date(p.updated_at).toLocaleDateString()}</span>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge tone={p.status === 'analyzed' ? 'success' : 'warning'}>{p.status}</Badge>
                      <ArrowRight className="h-4 w-4 text-slate-400" />
                    </div>
                  </Link>
                ))}
              </div>
            </Card>

            <Card className="p-5">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
                  Recent Change Impact Reports
                </h2>
              </div>
              {data.recent_changes.length === 0 ? (
                <p className="py-6 text-xs text-slate-500 dark:text-slate-400">
                  No change comparisons executed yet. Open a project to compare versions, commits, or diffs.
                </p>
              ) : (
                <div className="divide-y divide-slate-200 dark:divide-navy-800">
                  {data.recent_changes.map((c) => (
                    <Link
                      key={c.id}
                      to={`/projects/${c.project_id}/impact?changeId=${c.id}`}
                      className="flex items-center justify-between py-3 hover:bg-slate-50 dark:hover:bg-navy-800/50 -mx-2 px-2 rounded"
                    >
                      <div className="min-w-0 pr-3">
                        <div className="truncate text-sm font-medium text-slate-900 dark:text-slate-100">
                          {c.title}
                        </div>
                        <div className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
                          {c.project_name} · {c.compare_mode}
                        </div>
                      </div>
                      <RiskBadge category={c.risk_category} score={c.risk_score} />
                    </Link>
                  ))}
                </div>
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
