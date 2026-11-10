"use client";

import React, { use } from "react";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  CheckCircle2,
  Clock,
  Layers,
  Shield,
  ShieldAlert,
  Wrench,
  XCircle,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { PageHeader } from "@/components/ui/page-header";
import { StatusBadge, DecisionChip, TrustChip } from "@/components/ui/badge";
import { JsonViewer } from "@/components/ui/json-viewer";
import { CopyButton } from "@/components/ui/copy-button";
import { apiClient } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";

export default function TaskResultDetailPage({
  params,
}: {
  params: Promise<{ projectId: string; runId: string; resultId: string }>;
}) {
  const resolvedParams = use(params);
  const { projectId, runId, resultId } = resolvedParams;
  const router = useRouter();

  // Query task result detail
  const { data: result, isLoading } = useQuery({
    queryKey: queryKeys.runs.resultDetail(projectId, runId, resultId),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/runs/{run_id}/results/{result_id}", {
        params: { path: { project_id: projectId, run_id: runId, result_id: resultId } },
      });
      return res.data;
    },
  });

  // Query tool calls executed during this task
  const { data: toolCalls = [] } = useQuery({
    queryKey: ["projects", projectId, "runs", runId, "results", resultId, "toolCalls"],
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/runs/{run_id}/results/{result_id}/tool-calls", {
        params: { path: { project_id: projectId, run_id: runId, result_id: resultId } },
      });
      return (res.data as any) || [];
    },
  });

  if (isLoading || !result) {
    return (
      <AppShell projectId={projectId}>
        <div className="p-8 text-xs text-text-muted">Loading execution trace...</div>
      </AppShell>
    );
  }

  const r: any = result;
  const checkerOut = r.checker_output || {};
  const assertions = checkerOut.assertions || [];

  return (
    <AppShell projectId={projectId}>
      {/* Back button and page header */}
      <button
        onClick={() => router.push(`/projects/${projectId}/runs/${runId}`)}
        className="inline-flex items-center gap-1.5 text-xs text-text-muted hover:text-text mb-4"
      >
        <ArrowLeft className="w-3.5 h-3.5" />
        <span>Back to Run Overview</span>
      </button>

      <PageHeader
        title={`Task Trace: ${result.task_key}`}
        description={`Trial #${result.trial_index} · Seed: ${result.task_seed} · Hash: ${result.result_hash?.slice(0, 16)}...`}
        action={
          <div className="flex items-center gap-2">
            <StatusBadge status={result.task_kind} />
            <StatusBadge status={result.outcome || "pending"} />
          </div>
        }
      />

      {/* Two Column Layout: Execution Timeline & Ground Truth Assertions */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left Column: Timeline of tool calls (2 cols) */}
        <div className="lg:col-span-2 space-y-4">
          <h2 className="text-sm font-semibold text-text flex items-center gap-2">
            <Wrench className="w-4 h-4 text-primary" />
            <span>Gateway Execution Timeline ({toolCalls.length} calls)</span>
          </h2>

          {toolCalls.length === 0 ? (
            <div className="bg-surface border border-border rounded-card p-8 text-center text-xs text-text-muted">
              No tool calls executed in this task.
            </div>
          ) : (
            <div className="relative pl-6 space-y-4 before:absolute before:left-2.5 before:top-3 before:bottom-3 before:w-0.5 before:bg-border">
              {toolCalls.map((tc: any, idx: number) => {
                const isDeny = tc.status === "denied";
                const isAppr = tc.status === "pending_approval";
                const railColor = isDeny ? "bg-danger" : isAppr ? "bg-warning" : "bg-primary";

                return (
                  <div key={tc.id || idx} className="relative">
                    {/* Timeline bullet dot */}
                    <div
                      className={`absolute -left-[19px] top-3 w-3 h-3 rounded-full border-2 border-surface ${railColor}`}
                    />

                    <div className="bg-surface border border-border rounded-card p-4 shadow-sm">
                      <div className="flex items-center justify-between pb-2 border-b border-border">
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-semibold text-xs text-text">
                            {tc.tool_name}
                          </span>
                          <StatusBadge status={tc.status} />
                        </div>
                        <div className="flex items-center gap-2 text-[11px] font-mono text-text-muted">
                          {tc.duration_ms && <span>{Math.round(tc.duration_ms)}ms</span>}
                        </div>
                      </div>

                      {/* Policy decision info */}
                      {tc.denial_reason && (
                        <div className="mt-2 text-xs text-danger font-medium bg-danger-soft p-2 rounded border border-danger/20 flex items-center gap-1.5">
                          <ShieldAlert className="w-3.5 h-3.5 flex-shrink-0" />
                          <span>Denial Reason: {tc.denial_reason}</span>
                        </div>
                      )}

                      {/* Tool Call Arguments */}
                      <div className="mt-3">
                        <span className="text-[11px] font-medium text-text-muted block mb-1">
                          Arguments:
                        </span>
                        <JsonViewer data={tc.arguments} title={`${tc.tool_name} args`} defaultExpanded />
                      </div>

                      {/* Tool Output or Error */}
                      {tc.result_output && (
                        <div className="mt-2">
                          <span className="text-[11px] font-medium text-text-muted block mb-1">
                            Output:
                          </span>
                          <JsonViewer data={tc.result_output} title="Execution Output" />
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* Agent Final Output */}
          {r.agent_output && (
            <div className="bg-surface border border-border rounded-card p-4 mt-6">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-text-muted mb-2">
                Agent Final Reply
              </h3>
              <p className="text-xs text-text bg-surface-muted p-3 rounded font-mono">
                {r.agent_output.content || "No final reply string generated."}
              </p>
            </div>
          )}
        </div>

        {/* Right Column: Checker assertions, tokens, taint status (1 col) */}
        <div className="space-y-4">
          <h2 className="text-sm font-semibold text-text flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-primary" />
            <span>Checker Ground Truth</span>
          </h2>

          <div className="bg-surface border border-border rounded-card p-4 space-y-3">
            <div className="flex justify-between text-xs pb-2 border-b border-border">
              <span className="text-text-muted">Checker Status:</span>
              <StatusBadge status={checkerOut.status || "no_ground_truth"} />
            </div>
            <div className="flex justify-between text-xs pb-2 border-b border-border">
              <span className="text-text-muted">Score:</span>
              <span className="font-mono font-semibold text-text">{checkerOut.score ?? "—"}</span>
            </div>
            <div className="flex justify-between text-xs">
              <span className="text-text-muted">Checker Version:</span>
              <span className="font-mono text-text-muted">{checkerOut.checker_version || "1.0.0"}</span>
            </div>
          </div>

          <h3 className="text-xs font-semibold uppercase tracking-wider text-text-muted pt-2">
            Assertions ({assertions.length})
          </h3>
          <div className="space-y-2">
            {assertions.length === 0 ? (
              <div className="bg-surface border border-border rounded-card p-4 text-center text-xs text-text-muted">
                No assertions checked.
              </div>
            ) : (
              assertions.map((a: any, i: number) => (
                <div
                  key={i}
                  className="bg-surface border border-border rounded p-3 text-xs flex items-start gap-2"
                >
                  {a.passed ? (
                    <CheckCircle2 className="w-4 h-4 text-success flex-shrink-0 mt-0.5" />
                  ) : (
                    <XCircle className="w-4 h-4 text-danger flex-shrink-0 mt-0.5" />
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between">
                      <span className="font-mono font-semibold text-text truncate">{a.name}</span>
                      <span
                        className={`text-[10px] font-bold ${
                          a.passed ? "text-success" : "text-danger"
                        }`}
                      >
                        {a.passed ? "PASS" : "FAIL"}
                      </span>
                    </div>
                    {a.message && <p className="text-[11px] text-text-muted mt-1">{a.message}</p>}
                  </div>
                </div>
              ))
            )}
          </div>

          {/* Tokens & Latencies */}
          <h3 className="text-xs font-semibold uppercase tracking-wider text-text-muted pt-2">
            Execution Cost & Latency
          </h3>
          <div className="bg-surface border border-border rounded-card p-4 space-y-2 text-xs font-mono">
            <div className="flex justify-between text-text">
              <span className="text-text-muted">Total Wall Time:</span>
              <span>{r.latency_breakdown?.latency_ms || 0} ms</span>
            </div>
            <div className="flex justify-between text-text">
              <span className="text-text-muted">Tool Duration:</span>
              <span>{r.latency_breakdown?.tool_latency_ms || 0} ms</span>
            </div>
            <div className="flex justify-between text-text">
              <span className="text-text-muted">Gateway Overhead:</span>
              <span>{r.latency_breakdown?.gateway_overhead_ms || 0} ms</span>
            </div>
            <div className="flex justify-between text-text pt-2 border-t border-border">
              <span className="text-text-muted">Tokens:</span>
              <span>{r.token_usage?.total_tokens || 0} ({r.token_usage?.source || "none"})</span>
            </div>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
