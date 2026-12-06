import React, { useState } from 'react';
import type { ChangedFileItem } from '../../types/api';
import { Badge } from '../ui/Primitives';

export function DiffViewer({ files }: { files: ChangedFileItem[] }) {
  const [selectedIdx, setSelectedIdx] = useState(0);
  if (files.length === 0) {
    return <p className="text-xs text-slate-500">No changed files recorded.</p>;
  }

  const active = files[selectedIdx] || files[0];
  const hasBeforeAfter =
    (active.before_lines && active.before_lines.length > 0) ||
    (active.after_lines && active.after_lines.length > 0);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        {files.map((f, idx) => (
          <button
            key={f.file_path}
            type="button"
            onClick={() => setSelectedIdx(idx)}
            className={`flex items-center gap-2 rounded-md border px-3 py-1.5 text-xs font-mono transition-colors ${
              idx === selectedIdx
                ? 'border-blue-500 bg-blue-500/10 text-blue-400'
                : 'border-slate-200 dark:border-navy-700 text-slate-400 hover:border-slate-500'
            }`}
          >
            <span>{f.file_path}</span>
            <span className="text-emerald-400">+{f.lines_added}</span>
            <span className="text-red-400">-{f.lines_deleted}</span>
          </button>
        ))}
      </div>

      <div className="rounded-lg border border-slate-200 bg-navy-950 dark:border-navy-800 overflow-hidden">
        <div className="flex items-center justify-between border-b border-navy-800 bg-navy-900 px-3 py-2 text-xs">
          <span className="font-mono text-slate-200">{active.file_path}</span>
          <Badge tone={active.change_type === 'deleted' ? 'critical' : active.change_type === 'added' ? 'success' : 'blue'}>
            {active.change_type}
          </Badge>
        </div>

        {hasBeforeAfter ? (
          <div className="grid grid-cols-1 divide-y divide-navy-800 lg:grid-cols-2 lg:divide-x lg:divide-y-0">
            <div className="overflow-x-auto p-3">
              <div className="mb-1.5 text-[11px] font-semibold uppercase text-red-400">Before (Base)</div>
              <pre className="font-mono text-[11px] leading-5 text-slate-300">
                {(active.before_lines || []).map((ln, i) => `${String(i + 1).padStart(3, ' ')} | ${ln}`).join('\n') || '(file added)'}
              </pre>
            </div>
            <div className="overflow-x-auto p-3">
              <div className="mb-1.5 text-[11px] font-semibold uppercase text-emerald-400">After (Head)</div>
              <pre className="font-mono text-[11px] leading-5 text-slate-300">
                {(active.after_lines || []).map((ln, i) => `${String(i + 1).padStart(3, ' ')} | ${ln}`).join('\n') || '(file deleted)'}
              </pre>
            </div>
          </div>
        ) : (
          <pre className="overflow-x-auto p-3 font-mono text-[11px] leading-5 text-slate-300">
            {active.diff_text || 'No line diff available.'}
          </pre>
        )}
      </div>
    </div>
  );
}
