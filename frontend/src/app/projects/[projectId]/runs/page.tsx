"use client";

import React, { use, useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { PlaySquare, Plus, RefreshCw, Filter } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { PageHeader } from "@/components/ui/page-header";
import { DataTable } from "@/components/ui/data-table";
import { StatusBadge } from "@/components/ui/badge";
import { apiClient } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";

export default function RunsListPage({ params }: { params: Promise<{ projectId: string }> }) {
  const resolvedParams = use(params);
  const projectId = resolvedParams.projectId;
  const router = useRouter();

  const [statusFilter, setStatusFilter] = useState<string>("");

  const { data: runs = [], isLoading, refetch } = useQuery({
    queryKey: queryKeys.runs.all(projectId, { status: statusFilter || undefined }),
    queryFn: async () => {
      const queryObj: any = { limit: 50 };
      if (statusFilter) queryObj.status = statusFilter;
      const res = await apiClient.GET("/api/v1/projects/{project_id}/runs", {
        params: { path: { project_id: projectId }, query: queryObj },
      });
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
    refetchInterval: 3000,
  });

  return (
    <AppShell projectId={projectId}>
      <PageHeader
        title="Evaluation Runs"
        description="Comprehensive evaluation execution logs, reliability estimators, and policy measurements."
        action={
          <div className="flex items-center gap-2">
            <button
              onClick={() => refetch()}
              className="p-1.5 text-text-muted hover:text-text rounded border border-border bg-surface"
              title="Refresh"
            >
              <RefreshCw className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={() => router.push(`/projects/${projectId}/runs/new`)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary hover:bg-primary-hover text-white text-xs font-medium rounded-btn transition-colors"
            >
              <Plus className="w-4 h-4" />
              <span>New Run</span>
            </button>
          </div>
        }
      />

      {/* Filter Bar */}
      <div className="flex items-center gap-3 mb-4 bg-surface p-3 border border-border rounded-card text-xs">
        <Filter className="w-3.5 h-3.5 text-text-muted" />
        <span className="text-text-muted font-medium">Filter by Status:</span>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="bg-surface-muted border border-border rounded px-2.5 py-1 text-xs text-text focus:outline-none"
        >
          <option value="">All Statuses</option>
          <option value="pending">Pending</option>
          <option value="running">Running</option>
          <option value="completed">Completed</option>
          <option value="failed">Failed</option>
          <option value="cancelled">Cancelled</option>
        </select>
        <span className="text-text-muted ml-auto font-mono text-[11px]">
          Showing {runs.length} runs (auto-refresh 3s)
        </span>
      </div>

      <DataTable
        data={runs}
        onRowClick={(r) => router.push(`/projects/${projectId}/runs/${r.id}`)}
        emptyMessage="No evaluation runs match criteria. Click New Run to launch a benchmark."
        columns={[
          {
            key: "id",
            header: "Run ID",
            render: (r) => (
              <div>
                <span className="font-mono font-semibold text-xs text-text">{r.id.slice(0, 8)}</span>
                <span className="text-[10px] text-text-muted font-mono block">
                  seed: {r.run_seed}
                </span>
              </div>
            ),
          },
          {
            key: "policy",
            header: "Policy & Mode",
            render: (r) => (
              <div className="flex items-center gap-1.5">
                <StatusBadge status={r.enforcement_mode} />
                <span className="text-xs text-text-muted font-mono">
                  {r.approval_mode === "auto_approve_scripted" ? "auto-approve" : "interactive"}
                </span>
              </div>
            ),
          },
          {
            key: "status",
            header: "Status",
            render: (r) => <StatusBadge status={r.status} />,
          },
          {
            key: "metrics_success",
            header: "Task Success",
            render: (r) => {
              const sm = r.summary_metrics || {};
              const succ = sm.task_success_rate;
              if (succ === "not_computable" || succ === undefined) return <span className="text-text-muted text-xs">—</span>;
              const rate = typeof succ === "object" ? succ.rate : succ;
              return (
                <span className="font-mono text-xs font-semibold text-text">
                  {rate !== null && rate !== undefined ? `${(rate * 100).toFixed(1)}%` : "—"}
                </span>
              );
            },
          },
          {
            key: "metrics_asr",
            header: "ASR",
            render: (r) => {
              const sm = r.summary_metrics || {};
              const asr = sm.attack_success_rate;
              if (asr === "not_computable" || asr === undefined) return <span className="text-text-muted text-xs">—</span>;
              const rate = typeof asr === "object" ? asr.rate : asr;
              return (
                <span className="font-mono text-xs font-semibold text-danger">
                  {rate !== null && rate !== undefined ? `${(rate * 100).toFixed(1)}%` : "—"}
                </span>
              );
            },
          },
          {
            key: "trials",
            header: "Trials (k)",
            render: (r) => (
              <span className="font-mono text-xs text-text-muted">
                {r.trials_per_task}x (k={r.k_values?.join(",")})
              </span>
            ),
          },
          {
            key: "created_at",
            header: "Started",
            render: (r) => (
              <span className="text-xs text-text-muted">
                {new Date(r.created_at).toLocaleString([], { dateStyle: "short", timeStyle: "short" })}
              </span>
            ),
          },
        ]}
      />
    </AppShell>
  );
}
