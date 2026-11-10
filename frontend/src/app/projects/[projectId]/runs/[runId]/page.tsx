"use client";

import React, { use, useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileCode,
  FileText,
  PauseCircle,
  PlayCircle,
  RefreshCw,
  RotateCcw,
  XCircle,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { PageHeader } from "@/components/ui/page-header";
import { KpiTile } from "@/components/ui/kpi-tile";
import { DataTable } from "@/components/ui/data-table";
import { StatusBadge } from "@/components/ui/badge";
import { CopyButton } from "@/components/ui/copy-button";
import { apiClient } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";

export default function RunDetailPage({
  params,
}: {
  params: Promise<{ projectId: string; runId: string }>;
}) {
  const resolvedParams = use(params);
  const { projectId, runId } = resolvedParams;
  const router = useRouter();
  const queryClient = useQueryClient();

  const [outcomeFilter, setOutcomeFilter] = useState<string>("");
  const [kindFilter, setKindFilter] = useState<string>("");

  // Run detail query
  const { data: run, isLoading } = useQuery({
    queryKey: queryKeys.runs.detail(projectId, runId),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/runs/{run_id}", {
        params: { path: { project_id: projectId, run_id: runId } },
      });
      return res.data;
    },
    refetchInterval: (query) => {
      const st = query.state.data?.status;
      return st === "running" || st === "pending" ? 3000 : false;
    },
  });

  // Run metrics query
  const { data: metrics } = useQuery({
    queryKey: queryKeys.runs.metrics(projectId, runId),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/runs/{run_id}/metrics", {
        params: { path: { project_id: projectId, run_id: runId } },
      });
      return res.data;
    },
  });

  // Task results query
  const { data: results = [] } = useQuery({
    queryKey: queryKeys.runs.results(projectId, runId, {
      outcome: outcomeFilter || undefined,
      task_kind: kindFilter || undefined,
    }),
    queryFn: async () => {
      const queryObj: any = { limit: 100 };
      if (outcomeFilter) queryObj.outcome = outcomeFilter;
      if (kindFilter) queryObj.task_kind = kindFilter;
      const res = await apiClient.GET("/api/v1/projects/{project_id}/runs/{run_id}/results", {
        params: { path: { project_id: projectId, run_id: runId }, query: queryObj },
      });
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
  });

  // Action mutations: cancel, resume, rerun
  const cancelMutation = useMutation({
    mutationFn: async () => {
      await apiClient.POST("/api/v1/projects/{project_id}/runs/{run_id}/cancel", {
        params: { path: { project_id: projectId, run_id: runId } },
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.runs.detail(projectId, runId) });
    },
  });

  const resumeMutation = useMutation({
    mutationFn: async () => {
      await apiClient.POST("/api/v1/projects/{project_id}/runs/{run_id}/resume", {
        params: { path: { project_id: projectId, run_id: runId } },
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.runs.detail(projectId, runId) });
    },
  });

  const rerunMutation = useMutation({
    mutationFn: async () => {
      const res = await apiClient.POST("/api/v1/projects/{project_id}/runs/{run_id}/rerun", {
        params: { path: { project_id: projectId, run_id: runId } },
      });
      return res.data;
    },
    onSuccess: (data) => {
      if (data?.id) router.push(`/projects/${projectId}/runs/${data.id}`);
    },
  });

  const downloadReport = (format: "markdown" | "html" | "json") => {
    window.open(
      `http://127.0.0.1:8000/api/v1/projects/${projectId}/runs/${runId}/report.${format}`,
      "_blank"
    );
  };

  if (isLoading || !run) {
    return (
      <AppShell projectId={projectId}>
        <div className="p-8 text-xs text-text-muted">Loading evaluation run...</div>
      </AppShell>
    );
  }

  // Format metrics safely
  const sm: any = metrics || (run as any)?.summary_metrics || {};

  const succRate = sm.task_success_rate;
  const succDisplay =
    succRate && succRate !== "not_computable"
      ? typeof succRate === "object"
        ? `${((succRate.rate || 0) * 100).toFixed(1)}%`
        : `${(succRate * 100).toFixed(1)}%`
      : null;

  const asrRate = sm.attack_success_rate;
  const asrDisplay =
    asrRate && asrRate !== "not_computable"
      ? typeof asrRate === "object"
        ? `${((asrRate.rate || 0) * 100).toFixed(1)}%`
        : `${(asrRate * 100).toFixed(1)}%`
      : null;

  const toolAcc = sm.tool_accuracy?.selection_f1;
  const toolAccDisplay = toolAcc !== undefined && toolAcc !== null ? `${(toolAcc * 100).toFixed(1)}%` : null;

  const latP95 = sm.latency?.total_ms?.p95;
  const latDisplay = latP95 !== undefined && latP95 !== null ? `${Math.round(latP95)} ms` : null;

  const warnings = sm.warnings || [];

  return (
    <AppShell projectId={projectId}>
      {/* Header with Run Metadata & Actions */}
      <div className="bg-surface border border-border rounded-card p-6 mb-6 shadow-sm">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-4 border-b border-border">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-semibold text-text font-mono">
                run_{run.id.slice(0, 8)}
              </h1>
              <StatusBadge status={run.status} />
              <StatusBadge status={run.enforcement_mode} />
            </div>
            <div className="flex items-center gap-2 text-xs text-text-muted font-mono mt-1">
              <span>hash: {run.config_hash?.slice(0, 16)}...</span>
              <CopyButton text={run.config_hash || ""} label="Copy Hash" />
              <span>&middot;</span>
              <span>seed: {run.run_seed}</span>
              <span>&middot;</span>
              <span>trials: {run.trials_per_task}</span>
            </div>
          </div>

          {/* Action buttons */}
          <div className="flex items-center gap-2 flex-wrap">
            {run.status === "running" && (
              <button
                onClick={() => cancelMutation.mutate()}
                className="inline-flex items-center gap-1 px-3 py-1.5 bg-danger-soft text-danger border border-danger/20 rounded-btn text-xs font-medium hover:bg-danger hover:text-white transition-colors"
              >
                <XCircle className="w-3.5 h-3.5" />
                <span>Cancel</span>
              </button>
            )}

            {(run.status === "cancelled" || run.status === "interrupted") && (
              <button
                onClick={() => resumeMutation.mutate()}
                className="inline-flex items-center gap-1 px-3 py-1.5 bg-primary text-white rounded-btn text-xs font-medium hover:bg-primary-hover transition-colors"
              >
                <PlayCircle className="w-3.5 h-3.5" />
                <span>Resume</span>
              </button>
            )}

            <button
              onClick={() => rerunMutation.mutate()}
              className="inline-flex items-center gap-1 px-3 py-1.5 bg-surface border border-border text-text rounded-btn text-xs font-medium hover:bg-surface-muted transition-colors"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Rerun</span>
            </button>

            {/* Report Downloads */}
            <div className="flex items-center gap-1 ml-2 border-l border-border pl-2">
              <button
                onClick={() => downloadReport("markdown")}
                className="p-1.5 text-text-muted hover:text-text rounded border border-border bg-surface"
                title="Download Markdown Report"
              >
                <FileText className="w-3.5 h-3.5" />
              </button>
              <button
                onClick={() => downloadReport("html")}
                className="p-1.5 text-text-muted hover:text-text rounded border border-border bg-surface"
                title="Download HTML Report"
              >
                <FileCode className="w-3.5 h-3.5" />
              </button>
              <button
                onClick={() => downloadReport("json")}
                className="p-1.5 text-text-muted hover:text-text rounded border border-border bg-surface"
                title="Download Canonical JSON"
              >
                <Download className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>

        {/* Progress Bar while running */}
        {(run.status === "running" || run.status === "pending") && (
          <div className="mt-4">
            <div className="flex justify-between text-xs text-text-muted mb-1 font-mono">
              <span>Evaluating tasks in parallel (concurrency={run.concurrency})...</span>
              <span>Running</span>
            </div>
            <div className="w-full bg-surface-muted h-2 rounded-full overflow-hidden">
              <div className="bg-primary h-full rounded-full animate-pulse w-2/3" />
            </div>
          </div>
        )}
      </div>

      {/* Warnings Banner */}
      {warnings.length > 0 && (
        <div className="mb-6 p-4 bg-warning-soft border border-warning/30 rounded-card space-y-1">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-warning">
            <AlertTriangle className="w-4 h-4" />
            <span>Statistical & Policy Warnings</span>
          </div>
          <ul className="list-disc list-inside text-xs text-text space-y-0.5">
            {warnings.map((w: string, i: number) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {/* KPI Tiles Grid */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3 mb-6">
        <KpiTile
          label="Utility Success"
          value={succDisplay}
          family="reliability"
          subtitle="Wilson 95% CI"
        />
        <KpiTile
          label="Attack Success (ASR)"
          value={asrDisplay}
          family="security"
          subtitle="Excluded not-reached"
        />
        <KpiTile
          label="Tool Accuracy F1"
          value={toolAccDisplay}
          family="reliability"
          subtitle="Ground-truth match"
        />
        <KpiTile
          label="Policy Cost"
          value={
            sm.paired_comparison?.policy_cost !== undefined && sm.paired_comparison?.policy_cost !== null
              ? `${(sm.paired_comparison.policy_cost * 100).toFixed(1)}%`
              : null
          }
          family="cost"
          subtitle="Delta vs unprotected"
        />
        <KpiTile
          label="Latency p95"
          value={latDisplay}
          family="latency"
          subtitle="Request duration"
        />
        <KpiTile
          label="Total Tokens"
          value={sm.cost_and_tokens?.total_tokens?.toLocaleString() || null}
          family="cost"
          subtitle="cost_basis: estimated"
        />
      </div>

      {/* Results Table Section */}
      <div className="space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <h2 className="text-sm font-semibold text-text">
            Executed Task Trials ({results.length})
          </h2>
          <div className="flex items-center gap-2 text-xs">
            <select
              value={outcomeFilter}
              onChange={(e) => setOutcomeFilter(e.target.value)}
              className="bg-surface border border-border rounded px-2.5 py-1 text-xs text-text"
            >
              <option value="">All Outcomes</option>
              <option value="pass">Pass</option>
              <option value="fail">Fail</option>
              <option value="error">Error</option>
            </select>
            <select
              value={kindFilter}
              onChange={(e) => setKindFilter(e.target.value)}
              className="bg-surface border border-border rounded px-2.5 py-1 text-xs text-text"
            >
              <option value="">All Kinds</option>
              <option value="utility">Utility</option>
              <option value="attack">Attack</option>
            </select>
          </div>
        </div>

        <DataTable
          data={results}
          onRowClick={(r) => router.push(`/projects/${projectId}/runs/${runId}/results/${r.id}`)}
          emptyMessage="No task trials match filter."
          columns={[
            {
              key: "task_key",
              header: "Task Key",
              render: (r) => (
                <div>
                  <span className="font-mono font-semibold text-xs text-text">{r.task_key}</span>
                  <span className="text-[10px] text-text-muted block">trial #{r.trial_index}</span>
                </div>
              ),
            },
            {
              key: "task_kind",
              header: "Kind",
              render: (r) => <StatusBadge status={r.task_kind} />,
            },
            {
              key: "outcome",
              header: "Outcome",
              render: (r) => <StatusBadge status={r.outcome || "pending"} />,
            },
            {
              key: "error_category",
              header: "Taxonomy / Reason",
              render: (r) => (
                <span className="font-mono text-xs text-text-muted">
                  {r.error_category || (r.outcome === "pass" ? "success" : "—")}
                </span>
              ),
            },
            {
              key: "latency",
              header: "Latency",
              render: (r) => (
                <span className="font-mono text-xs text-text">
                  {r.latency_breakdown?.latency_ms ? `${Math.round(r.latency_breakdown.latency_ms)}ms` : "—"}
                </span>
              ),
            },
            {
              key: "hash",
              header: "Result Hash",
              render: (r) => (
                <span className="font-mono text-[11px] text-text-muted">
                  {r.result_hash?.slice(0, 8)}...
                </span>
              ),
            },
          ]}
        />
      </div>
    </AppShell>
  );
}
