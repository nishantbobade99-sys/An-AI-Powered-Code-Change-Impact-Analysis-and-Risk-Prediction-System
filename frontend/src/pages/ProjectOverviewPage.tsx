import React, { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  AlertCircle,
  Bot,
  ChevronRight,
  Database,
  FileCode2,
  Folder,
  GitCompare,
  Globe,
  Network,
  TestTube2,
} from 'lucide-react';
import { api } from '../services/api';
import type { DirectoryTreeNode } from '../types/api';
import { Badge, Card, LoadingSpinner } from '../components/ui/Primitives';

function TreeNodeView({
  node,
  onSelectFile,
}: {
  node: DirectoryTreeNode;
  onSelectFile: (path: string) => void;
}) {
  const [open, setOpen] = useState(true);
  if (node.type === 'file') {
    return (
      <button
        type="button"
        onClick={() => onSelectFile(node.path)}
        className="flex w-full items-center gap-2 rounded px-2 py-1 text-left text-xs text-slate-700 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-navy-800"
      >
        <FileCode2 className="h-3.5 w-3.5 text-slate-400 shrink-0" />
        <span className="truncate font-mono">{node.name}</span>
      </button>
    );
  }
  return (
    <div className="pl-2">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="flex w-full items-center gap-1.5 rounded px-1.5 py-1 text-left text-xs font-medium text-slate-800 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-navy-800"
      >
        <ChevronRight className={`h-3.5 w-3.5 transition-transform ${open ? 'rotate-90' : ''}`} />
        <Folder className="h-3.5 w-3.5 text-blue-400 shrink-0" />
        <span className="truncate">{node.name}</span>
      </button>
      {open && node.children && (
        <div className="border-l border-slate-200 pl-2 dark:border-navy-800">
          {node.children.map((child) => (
            <TreeNodeView key={child.path} node={child} onSelectFile={onSelectFile} />
          ))}
        </div>
      )}
    </div>
  );
}

export function ProjectOverviewPage() {
  const { projectId = '' } = useParams();
  const [selectedVersionId, setSelectedVersionId] = useState<string | undefined>(undefined);
  const [previewPath, setPreviewPath] = useState<string | null>(null);

  const { data, isLoading, error } = useQuery({
    queryKey: ['project-overview', projectId, selectedVersionId],
    queryFn: () => api.getProjectOverview(projectId, selectedVersionId),
    enabled: Boolean(projectId),
  });

  const { data: previewFile } = useQuery({
    queryKey: ['file-content', projectId, previewPath, selectedVersionId],
    queryFn: () => api.getFileContent(projectId, previewPath!, selectedVersionId),
    enabled: Boolean(projectId && previewPath),
  });

  if (isLoading) return <LoadingSpinner label="Loading project architecture..." />;
  if (error || !data) {
    return (
      <Card className="p-6 text-sm text-red-400">
        {error instanceof Error ? error.message : 'Unable to load project overview.'}
      </Card>
    );
  }

  const inv = data.inventory;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-xl font-semibold text-slate-900 dark:text-white">{data.project.name}</h1>
            <Badge tone="blue">{data.project.source_type.toUpperCase()}</Badge>
            <Badge tone={data.project.status === 'analyzed' ? 'success' : 'warning'}>
              {data.project.status}
            </Badge>
          </div>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            {data.repository?.url || data.project.description || 'ZIP snapshot project'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {data.versions.length > 1 && (
            <select
              value={selectedVersionId || data.latest_version?.id || ''}
              onChange={(e) => setSelectedVersionId(e.target.value)}
              className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs dark:border-navy-700 dark:bg-navy-900 dark:text-slate-100"
            >
              {data.versions.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.version_label}
                </option>
              ))}
            </select>
          )}
          <Link
            to={`/projects/${projectId}/graph`}
            className="inline-flex items-center gap-1.5 rounded-md bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-500"
          >
            <Network className="h-3.5 w-3.5" />
            Dependency Explorer
          </Link>
          <Link
            to={`/projects/${projectId}/impact`}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-navy-700 dark:bg-navy-850 dark:text-slate-200"
          >
            <GitCompare className="h-3.5 w-3.5" />
            Analyze Change Impact
          </Link>
          <Link
            to={`/projects/${projectId}/ai`}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-navy-700 dark:bg-navy-850 dark:text-slate-200"
          >
            <Bot className="h-3.5 w-3.5 text-violet-400" />
            AI Insights
          </Link>
        </div>
      </div>

      {/* Warnings */}
      {data.warnings.length > 0 && (
        <Card className="border-amber-500/30 bg-amber-500/5 p-4">
          <div className="flex items-start gap-2.5 text-xs text-amber-400">
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
            <div className="space-y-1">
              <div className="font-semibold">Analysis Scope & Limitations</div>
              {data.warnings.map((w, i) => (
                <div key={i}>{w}</div>
              ))}
            </div>
          </div>
        </Card>
      )}

      {/* Inventory Stats */}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
        {[
          { label: 'Analyzed Files', val: inv.analyzed_files ?? 0 },
          { label: 'Functions / Methods', val: inv.functions_count ?? 0 },
          { label: 'Classes / Models', val: inv.classes_count ?? 0 },
          { label: 'Dependency Edges', val: inv.dependency_edges_count ?? 0 },
          { label: 'API Endpoints', val: inv.api_endpoints_count ?? 0 },
          { label: 'Test Cases', val: data.test_summary.total_test_cases ?? 0 },
        ].map((item) => (
          <Card key={item.label} className="p-4">
            <div className="text-[11px] font-medium text-slate-500 dark:text-slate-400">{item.label}</div>
            <div className="mt-1 text-xl font-semibold text-slate-900 dark:text-white">{item.val}</div>
          </Card>
        ))}
      </div>

      {/* Languages & Frameworks */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card className="p-5">
          <h2 className="mb-3 text-sm font-semibold text-slate-900 dark:text-white">Languages & Parser Support</h2>
          <div className="space-y-2.5">
            {data.languages.map((l) => (
              <div key={l.language} className="space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-slate-800 dark:text-slate-200">{l.language}</span>
                  <div className="flex items-center gap-2">
                    <span className="text-slate-400">
                      {l.file_count} files · {l.line_count} lines ({l.percentage}%)
                    </span>
                    <Badge tone={l.parser_support === 'full' ? 'success' : l.parser_support === 'partial' ? 'blue' : 'warning'}>
                      {l.parser_support}
                    </Badge>
                  </div>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-navy-800">
                  <div className="h-full bg-blue-500" style={{ width: `${l.percentage}%` }} />
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card className="p-5">
          <h2 className="mb-3 text-sm font-semibold text-slate-900 dark:text-white">
            Detected Frameworks & Packages
          </h2>
          {data.frameworks.length === 0 ? (
            <p className="text-xs text-slate-500">No manifest or import-level frameworks detected.</p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {data.frameworks.map((fw, idx) => (
                <div
                  key={`${fw.name}-${idx}`}
                  className="rounded-md border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs dark:border-navy-700 dark:bg-navy-900"
                >
                  <span className="font-medium text-slate-900 dark:text-slate-100">{fw.name}</span>
                  <span className="ml-1.5 text-slate-400">({fw.category})</span>
                </div>
              ))}
            </div>
          )}

          {inv.graph_metrics?.top_central_nodes && inv.graph_metrics.top_central_nodes.length > 0 && (
            <div className="mt-5">
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                Top Central Modules (Hubs)
              </h3>
              <div className="space-y-1.5">
                {inv.graph_metrics.top_central_nodes.slice(0, 5).map((n) => (
                  <div key={n.symbol_uid} className="flex items-center justify-between text-xs">
                    <span className="truncate font-mono text-slate-700 dark:text-slate-300">
                      {n.name} <span className="text-slate-500">({n.file_path})</span>
                    </span>
                    <Badge tone="violet">in:{n.in_degree} out:{n.out_degree}</Badge>
                  </div>
                ))}
              </div>
            </div>
          )}
        </Card>
      </div>

      {/* API, DB Models, Tests */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="p-5">
          <div className="mb-3 flex items-center gap-2 text-sm font-semibold">
            <Globe className="h-4 w-4 text-blue-400" />
            <span>API Inventory ({data.api_endpoints.length})</span>
          </div>
          {data.api_endpoints.length === 0 ? (
            <p className="text-xs text-slate-500">No HTTP endpoints detected statically.</p>
          ) : (
            <div className="space-y-2 max-h-56 overflow-y-auto">
              {data.api_endpoints.map((ep) => (
                <div key={ep.id} className="rounded border border-slate-200 p-2 text-xs dark:border-navy-800">
                  <div className="font-mono font-medium text-blue-400">{ep.name}</div>
                  <div className="text-[11px] text-slate-500">
                    {ep.file_path}:{ep.start_line}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card className="p-5">
          <div className="mb-3 flex items-center gap-2 text-sm font-semibold">
            <Database className="h-4 w-4 text-violet-400" />
            <span>Database Models ({data.db_models.length})</span>
          </div>
          {data.db_models.length === 0 ? (
            <p className="text-xs text-slate-500">No ORM/entity models detected statically.</p>
          ) : (
            <div className="space-y-2 max-h-56 overflow-y-auto">
              {data.db_models.map((m) => (
                <div key={m.id} className="rounded border border-slate-200 p-2 text-xs dark:border-navy-800">
                  <div className="font-mono font-medium text-violet-400">{m.qualified_name}</div>
                  <div className="text-[11px] text-slate-500">
                    {m.file_path}:{m.start_line}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card className="p-5">
          <div className="mb-3 flex items-center gap-2 text-sm font-semibold">
            <TestTube2 className="h-4 w-4 text-emerald-400" />
            <span>Test Inventory ({data.test_summary.total_test_cases})</span>
          </div>
          {data.test_summary.test_files.length === 0 ? (
            <p className="text-xs text-slate-500">No test files discovered.</p>
          ) : (
            <div className="space-y-2 max-h-56 overflow-y-auto">
              {data.test_summary.test_files.map((tf) => (
                <div key={tf.file_path} className="flex items-center justify-between rounded border border-slate-200 p-2 text-xs dark:border-navy-800">
                  <span className="truncate font-mono text-slate-300">{tf.file_path}</span>
                  <Badge tone="success">
                    {tf.framework} · {tf.test_count}
                  </Badge>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      {/* Directory Tree & Code Preview */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card className="p-5 lg:col-span-5 max-h-[420px] overflow-y-auto">
          <h2 className="mb-3 text-sm font-semibold text-slate-900 dark:text-white">Directory Structure</h2>
          {data.directory_tree.map((node) => (
            <TreeNodeView key={node.path} node={node} onSelectFile={setPreviewPath} />
          ))}
        </Card>

        <Card className="p-5 lg:col-span-7 max-h-[420px] overflow-y-auto">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
              {previewPath ? `Source Preview: ${previewPath}` : 'Source File Inspector'}
            </h2>
          </div>
          {!previewPath ? (
            <p className="text-xs text-slate-500">
              Select a file from the directory tree on the left to inspect its source lines.
            </p>
          ) : (
            <pre className="overflow-x-auto rounded-md bg-slate-950 p-3 font-mono text-xs text-slate-200">
              {previewFile?.content || 'Loading source...'}
            </pre>
          )}
        </Card>
      </div>
    </div>
  );
}
