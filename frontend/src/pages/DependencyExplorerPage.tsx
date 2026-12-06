import React, { useMemo, useState } from 'react';
import { useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  Background,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  type Edge,
  type Node,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { Expand, Search, X } from 'lucide-react';
import { api } from '../services/api';
import { Badge, Button, Card, Input, LoadingSpinner } from '../components/ui/Primitives';

const TYPE_COLORS: Record<string, string> = {
  file: '#3b82f6',
  class: '#8b5cf6',
  function: '#06b6d4',
  method: '#6366f1',
  api_endpoint: '#10b981',
  db_model: '#f59e0b',
  test_case: '#ec4899',
};

export function DependencyExplorerPage() {
  const { projectId = '' } = useParams();
  const [search, setSearch] = useState('');
  const [nodeType, setNodeType] = useState('');
  const [language, setLanguage] = useState('');
  const [direction, setDirection] = useState<'both' | 'incoming' | 'outgoing'>('both');
  const [focusUid, setFocusUid] = useState<string>('');
  const [depth, setDepth] = useState<number>(2);
  const [selectedUid, setSelectedUid] = useState<string | null>(null);

  const { data: graphData, isLoading } = useQuery({
    queryKey: ['project-graph', projectId, search, nodeType, language, direction, focusUid, depth],
    queryFn: () =>
      api.getProjectGraph(projectId, {
        search: search || undefined,
        node_type: nodeType || undefined,
        language: language || undefined,
        focus_uid: focusUid || undefined,
        direction,
        depth,
        max_nodes: 140,
      }),
    enabled: Boolean(projectId),
  });

  const { data: compDetail, isLoading: detailLoading } = useQuery({
    queryKey: ['component-detail', projectId, selectedUid],
    queryFn: () => api.getComponentDetail(projectId, selectedUid!),
    enabled: Boolean(projectId && selectedUid),
  });

  const { nodes, edges } = useMemo(() => {
    if (!graphData) return { nodes: [] as Node[], edges: [] as Edge[] };

    // Group nodes cleanly into columns by symbol type for readable deterministic layout
    const layers: Record<string, number> = {
      api_endpoint: 0,
      file: 1,
      class: 2,
      function: 3,
      method: 4,
      db_model: 5,
      test_case: 6,
    };
    const buckets: Record<number, typeof graphData.nodes> = {};
    graphData.nodes.forEach((n) => {
      const col = layers[n.node_type] ?? 3;
      buckets[col] = buckets[col] || [];
      buckets[col].push(n);
    });

    const rfNodes: Node[] = [];
    Object.entries(buckets).forEach(([colStr, list]) => {
      const col = Number(colStr);
      list.forEach((n, rowIdx) => {
        const isSelected = n.symbol_uid === selectedUid;
        const color = TYPE_COLORS[n.node_type] || '#64748b';
        rfNodes.push({
          id: n.symbol_uid,
          position: { x: col * 260, y: rowIdx * 92 },
          data: {
            label: (
              <div className="text-left">
                <div className="flex items-center justify-between gap-1.5">
                  <span
                    className="inline-block h-2 w-2 rounded-full shrink-0"
                    style={{ backgroundColor: color }}
                  />
                  <span className="truncate text-xs font-semibold text-slate-100">{n.label}</span>
                  <span className="text-[9px] uppercase text-slate-400">{n.node_type}</span>
                </div>
                <div className="mt-0.5 truncate font-mono text-[10px] text-slate-400">
                  {n.file_path}
                </div>
              </div>
            ),
          },
          style: {
            width: 220,
            background: isSelected ? '#1e293b' : '#101828',
            border: isSelected ? `2px solid ${color}` : '1px solid #1f2c46',
            borderRadius: '8px',
            padding: '8px 10px',
            color: '#f8fafc',
          },
        });
      });
    });

    const rfEdges: Edge[] = graphData.edges.map((e) => {
      const highlighted =
        selectedUid && (e.source === selectedUid || e.target === selectedUid);
      return {
        id: e.id,
        source: e.source,
        target: e.target,
        label: e.edge_type,
        animated: Boolean(highlighted),
        markerEnd: {
          type: MarkerType.ArrowClosed,
          color: highlighted ? '#3b82f6' : '#475569',
        },
        style: {
          stroke: highlighted ? '#3b82f6' : '#475569',
          strokeWidth: highlighted ? 2 : 1,
          opacity: selectedUid && !highlighted ? 0.25 : 0.9,
        },
        labelStyle: { fill: '#94a3b8', fontSize: 9 },
        labelBgStyle: { fill: '#0b1120', fillOpacity: 0.85 },
      };
    });

    return { nodes: rfNodes, edges: rfEdges };
  }, [graphData, selectedUid]);

  return (
    <div className="flex h-[calc(100vh-7.5rem)] flex-col gap-4">
      {/* Toolbar */}
      <Card className="p-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-400" />
            <Input
              placeholder="Search symbol or file path..."
              className="pl-8 py-1.5 text-xs"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>

          <select
            value={nodeType}
            onChange={(e) => setNodeType(e.target.value)}
            className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs dark:border-navy-700 dark:bg-navy-900 dark:text-slate-100"
          >
            <option value="">All Node Types</option>
            <option value="file">Files</option>
            <option value="class">Classes</option>
            <option value="function">Functions</option>
            <option value="method">Methods</option>
            <option value="api_endpoint">API Endpoints</option>
            <option value="db_model">DB Models</option>
            <option value="test_case">Tests</option>
          </select>

          <select
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs dark:border-navy-700 dark:bg-navy-900 dark:text-slate-100"
          >
            <option value="">All Languages</option>
            <option value="Python">Python</option>
            <option value="TypeScript">TypeScript</option>
            <option value="JavaScript">JavaScript</option>
            <option value="Java">Java</option>
          </select>

          <select
            value={direction}
            onChange={(e) => setDirection(e.target.value as 'both' | 'incoming' | 'outgoing')}
            className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs dark:border-navy-700 dark:bg-navy-900 dark:text-slate-100"
          >
            <option value="both">Incoming & Outgoing</option>
            <option value="incoming">Incoming Dependents</option>
            <option value="outgoing">Outgoing Dependencies</option>
          </select>

          {focusUid && (
            <Button size="sm" variant="secondary" onClick={() => setFocusUid('')}>
              <X className="h-3.5 w-3.5" />
              Reset Focus
            </Button>
          )}

          <div className="ml-auto flex items-center gap-2 text-xs text-slate-400">
            <span>
              {graphData?.nodes.length || 0} / {graphData?.total_nodes || 0} nodes ·{' '}
              {graphData?.edges.length || 0} edges
            </span>
            {graphData?.truncated && <Badge tone="warning">Filtered View</Badge>}
          </div>
        </div>

        {/* Legend */}
        <div className="mt-2.5 flex flex-wrap items-center gap-3 border-t border-slate-200 pt-2 text-[11px] dark:border-navy-800">
          {Object.entries(TYPE_COLORS).map(([type, color]) => (
            <div key={type} className="flex items-center gap-1.5 text-slate-500 dark:text-slate-400">
              <span className="h-2 w-2 rounded-full" style={{ backgroundColor: color }} />
              <span>{type}</span>
            </div>
          ))}
        </div>
      </Card>

      {/* Main Graph + Details Panel */}
      <div className="relative flex flex-1 gap-4 min-h-0">
        <Card className="relative flex-1 overflow-hidden">
          {isLoading ? (
            <LoadingSpinner label="Building interactive dependency graph..." />
          ) : (
            <ReactFlow
              nodes={nodes}
              edges={edges}
              onNodeClick={(_, node) => setSelectedUid(node.id)}
              fitView
              minZoom={0.15}
              maxZoom={2}
            >
              <Background color="#1f2c46" gap={20} />
              <Controls />
              <MiniMap
                nodeColor="#3b82f6"
                maskColor="rgba(7, 11, 20, 0.7)"
                style={{ backgroundColor: '#0b1120' }}
              />
            </ReactFlow>
          )}
        </Card>

        {selectedUid && (
          <Card className="w-80 lg:w-96 shrink-0 overflow-y-auto p-4 space-y-4">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="text-xs font-semibold uppercase tracking-wider text-blue-400">
                  {compDetail?.node.node_type || 'Component'}
                </div>
                <h3 className="truncate text-sm font-semibold text-slate-900 dark:text-white">
                  {compDetail?.node.qualified_name || selectedUid}
                </h3>
                <div className="truncate font-mono text-[11px] text-slate-400">
                  {compDetail?.node.file_path}:{compDetail?.node.start_line}-{compDetail?.node.end_line}
                </div>
              </div>
              <button
                onClick={() => setSelectedUid(null)}
                className="rounded p-1 text-slate-400 hover:bg-navy-800"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex gap-2">
              <Button
                size="sm"
                variant="secondary"
                onClick={() => {
                  setFocusUid(selectedUid);
                  setDepth(2);
                }}
              >
                <Expand className="h-3.5 w-3.5" />
                Expand Neighborhood
              </Button>
            </div>

            {detailLoading ? (
              <LoadingSpinner label="Loading dependencies..." />
            ) : compDetail ? (
              <>
                {compDetail.node.signature && (
                  <pre className="overflow-x-auto rounded bg-navy-950 p-2 font-mono text-[11px] text-slate-200">
                    {compDetail.node.signature}
                  </pre>
                )}

                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div className="rounded border border-navy-800 p-2">
                    <div className="text-slate-400">Incoming (Dependents)</div>
                    <div className="text-base font-semibold">
                      {compDetail.incoming_dependencies.length}{' '}
                      <span className="text-[11px] font-normal text-slate-400">
                        ({compDetail.transitive_dependents_count} transitive)
                      </span>
                    </div>
                  </div>
                  <div className="rounded border border-navy-800 p-2">
                    <div className="text-slate-400">Outgoing (Dependencies)</div>
                    <div className="text-base font-semibold">
                      {compDetail.outgoing_dependencies.length}{' '}
                      <span className="text-[11px] font-normal text-slate-400">
                        ({compDetail.transitive_dependencies_count} transitive)
                      </span>
                    </div>
                  </div>
                </div>

                <div>
                  <h4 className="mb-1.5 text-xs font-semibold text-slate-300">
                    Incoming Dependents (Who calls/imports this)
                  </h4>
                  {compDetail.incoming_dependencies.length === 0 ? (
                    <p className="text-xs text-slate-500">No incoming dependencies.</p>
                  ) : (
                    <div className="space-y-1.5">
                      {compDetail.incoming_dependencies.map((d, idx) => (
                        <button
                          key={idx}
                          onClick={() => setSelectedUid(d.symbol_uid)}
                          className="w-full rounded border border-navy-800 bg-navy-900/60 p-2 text-left text-xs hover:border-blue-500/50"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-medium text-slate-100">{d.qualified_name}</span>
                            <Badge tone="blue">{d.edge_type}</Badge>
                          </div>
                          <div className="mt-0.5 font-mono text-[10px] text-slate-400">
                            {d.file_path} · {d.confidence}
                          </div>
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                <div>
                  <h4 className="mb-1.5 text-xs font-semibold text-slate-300">
                    Outgoing Dependencies (What this calls/imports)
                  </h4>
                  {compDetail.outgoing_dependencies.length === 0 ? (
                    <p className="text-xs text-slate-500">No outgoing dependencies.</p>
                  ) : (
                    <div className="space-y-1.5">
                      {compDetail.outgoing_dependencies.map((d, idx) => (
                        <button
                          key={idx}
                          onClick={() => setSelectedUid(d.symbol_uid)}
                          className="w-full rounded border border-navy-800 bg-navy-900/60 p-2 text-left text-xs hover:border-blue-500/50"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-medium text-slate-100">{d.qualified_name}</span>
                            <Badge tone="violet">{d.edge_type}</Badge>
                          </div>
                          <div className="mt-0.5 font-mono text-[10px] text-slate-400">
                            {d.file_path} · {d.confidence}
                          </div>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </>
            ) : null}
          </Card>
        )}
      </div>
    </div>
  );
}
