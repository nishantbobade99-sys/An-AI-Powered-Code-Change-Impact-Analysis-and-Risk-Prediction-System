import React, { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Bot, ExternalLink, Send, Sparkles } from 'lucide-react';
import { api } from '../services/api';
import { Badge, Button, Card, Input, LoadingSpinner } from '../components/ui/Primitives';

const QUICK_PROMPTS = [
  'Explain the architecture of this project.',
  'Which modules are the highest-centrality dependency hubs?',
  'Why is the latest change considered risky and what might regress?',
  'Which tests should I run before merging and where are coverage gaps?',
];

export function AiInsightsPage() {
  const { projectId = '' } = useParams();
  const queryClient = useQueryClient();
  const [question, setQuestion] = useState('');
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState('');

  const { data: history, isLoading } = useQuery({
    queryKey: ['ai-history', projectId],
    queryFn: () => api.getAiHistory(projectId),
    enabled: Boolean(projectId),
  });

  const handleAsk = async (q: string) => {
    const trimmed = q.trim();
    if (!trimmed) return;
    setError('');
    setAsking(true);
    try {
      await api.chatProject({ project_id: projectId, question: trimmed });
      setQuestion('');
      await queryClient.invalidateQueries({ queryKey: ['ai-history', projectId] });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to generate insight');
    } finally {
      setAsking(false);
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div>
        <div className="flex items-center gap-2">
          <Bot className="h-5 w-5 text-violet-400" />
          <h1 className="text-xl font-semibold text-slate-900 dark:text-white">
            AI Developer Insights
          </h1>
        </div>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Evidence-grounded architectural explanations and impact Q&amp;A. Repository content is isolated as untrusted data.
        </p>
      </div>

      {/* Quick Prompts & Input */}
      <Card className="p-5 space-y-4">
        <div className="flex flex-wrap gap-2">
          {QUICK_PROMPTS.map((qp) => (
            <button
              key={qp}
              type="button"
              onClick={() => handleAsk(qp)}
              disabled={asking}
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs text-slate-700 hover:border-blue-500/50 dark:border-navy-700 dark:bg-navy-900 dark:text-slate-300"
            >
              <Sparkles className="h-3 w-3 text-violet-400" />
              {qp}
            </button>
          ))}
        </div>

        {error && (
          <div className="rounded-md border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-400">
            {error}
          </div>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleAsk(question);
          }}
          className="flex gap-2"
        >
          <Input
            placeholder="Ask about dependencies, impact paths, regression risk, or missing tests..."
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
          />
          <Button type="submit" loading={asking}>
            <Send className="h-4 w-4" />
            Ask
          </Button>
        </form>
      </Card>

      {/* History */}
      {isLoading ? (
        <LoadingSpinner label="Loading AI insights..." />
      ) : !history || history.length === 0 ? (
        <Card className="p-6 text-center text-xs text-slate-500">
          Ask a question above to generate an evidence-grounded analysis explanation.
        </Card>
      ) : (
        <div className="space-y-4">
          {history.map((item) => (
            <Card key={item.id} className="p-5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-xs font-semibold text-blue-400">{item.prompt_summary}</div>
                <div className="flex items-center gap-2">
                  <Badge tone={item.status === 'generated' ? 'success' : 'warning'}>
                    {item.provider} · {item.status}
                  </Badge>
                  <span className="text-[11px] text-slate-400">
                    {new Date(item.created_at).toLocaleString()}
                  </span>
                </div>
              </div>

              <div className="whitespace-pre-wrap text-xs leading-relaxed text-slate-800 dark:text-slate-200">
                {item.response_text}
              </div>

              {item.citations.length > 0 && (
                <div className="border-t border-slate-200 pt-2.5 dark:border-navy-800">
                  <div className="mb-1.5 text-[11px] font-semibold uppercase text-slate-400">
                    Grounded Evidence Citations
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {item.citations.map((c, idx) => (
                      <Link
                        key={idx}
                        to={`/projects/${projectId}/graph`}
                        className="inline-flex items-center gap-1 rounded border border-slate-200 bg-slate-50 px-2 py-1 font-mono text-[11px] text-slate-700 hover:border-blue-500/50 dark:border-navy-700 dark:bg-navy-900 dark:text-slate-300"
                      >
                        <span>{c.label}</span>
                        <span className="text-slate-500">({c.file_path})</span>
                        <ExternalLink className="h-3 w-3 text-blue-400" />
                      </Link>
                    ))}
                  </div>
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
