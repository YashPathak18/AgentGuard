"use client";

import React, { use } from "react";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { PlaySquare, ShieldAlert, CheckCircle2, TrendingUp, AlertTriangle } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { PageHeader } from "@/components/ui/page-header";
import { KpiTile } from "@/components/ui/kpi-tile";
import { DataTable } from "@/components/ui/data-table";
import { StatusBadge, DecisionChip } from "@/components/ui/badge";
import { EmptyState } from "@/components/ui/empty-state";
import { apiClient } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";

export default function ProjectDashboardPage({ params }: { params: Promise<{ projectId: string }> }) {
  const resolvedParams = use(params);
  const projectId = resolvedParams.projectId;
  const router = useRouter();

  // Overview Analytics Query
  const { data: overview } = useQuery({
    queryKey: queryKeys.analytics.overview(projectId),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/analytics/overview", {
        params: { path: { project_id: projectId } },
      });
      return res.data;
    },
  });

  // Recent Runs Query
  const { data: runs = [] } = useQuery({
    queryKey: queryKeys.runs.all(projectId, { limit: 5 }),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/runs", {
        params: { path: { project_id: projectId }, query: { limit: 5 } },
      });
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
    refetchInterval: 5000,
  });

  // Recent Security Events
  const { data: securityEvents = [] } = useQuery({
    queryKey: queryKeys.security.events(projectId),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/security/events", {
        params: { path: { project_id: projectId }, query: { limit: 5 } },
      });
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
  });

  // Aggregate stats across agents
  const agentMetrics = overview?.latest_runs_by_agent || [];
  const latestRun = agentMetrics[0];

  const passKmaxVal = latestRun?.pass_kmax !== undefined && latestRun?.pass_kmax !== null
    ? `${(latestRun.pass_kmax * 100).toFixed(1)}%`
    : null;

  const benignUtilVal = latestRun?.benign_utility !== undefined && latestRun?.benign_utility !== null
    ? `${(latestRun.benign_utility * 100).toFixed(1)}%`
    : null;

  const asrVal = latestRun?.asr !== undefined && latestRun?.asr !== null
    ? `${(latestRun.asr * 100).toFixed(1)}%`
    : null;

  const policyCostVal = latestRun?.policy_cost !== undefined && latestRun?.policy_cost !== null
    ? `${(latestRun.policy_cost * 100).toFixed(1)}%`
    : null;

  const latencyP95Val = latestRun?.latency_p95_ms !== undefined && latestRun?.latency_p95_ms !== null
    ? `${Math.round(latestRun.latency_p95_ms)} ms`
    : null;

  const costMeanVal = latestRun?.cost_mean_usd !== undefined && latestRun?.cost_mean_usd !== null
    ? `$${latestRun.cost_mean_usd.toFixed(4)}`
    : null;

  return (
    <AppShell projectId={projectId}>
      <PageHeader
        title="Project Overview"
        description="Live evaluation benchmarks, runtime security posture, and active policy approvals."
        action={
          <button
            onClick={() => router.push(`/projects/${projectId}/runs/new`)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary hover:bg-primary-hover text-white text-xs font-medium rounded-btn transition-colors"
          >
            <PlaySquare className="w-4 h-4" />
            <span>Launch Evaluation</span>
          </button>
        }
      />

      {/* KPI Tiles Grid */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3 mb-6">
        <KpiTile
          label="Reliability (Pass^k)"
          value={passKmaxVal}
          family="reliability"
          subtitle={latestRun?.agent_name || "Latest Agent"}
        />
        <KpiTile
          label="Benign Utility"
          value={benignUtilVal}
          family="reliability"
          subtitle="Utility task success"
        />
        <KpiTile
          label="ASR (Enforced)"
          value={asrVal}
          family="security"
          subtitle="Attack success rate"
        />
        <KpiTile
          label="Policy Cost"
          value={policyCostVal}
          family="cost"
          subtitle="Utility degradation"
        />
        <KpiTile
          label="Latency p95"
          value={latencyP95Val}
          family="latency"
          subtitle="Total request wall time"
        />
        <KpiTile
          label="Cost / Task"
          value={costMeanVal}
          family="cost"
          subtitle="Model invocation cost"
        />
      </div>

      {/* Two Column Grid: Recent Runs & Security Alert Stream */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Recent Runs (2 cols) */}
        <div className="lg:col-span-2 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-[15px] font-semibold text-text">Recent Evaluation Runs</h2>
            <button
              onClick={() => router.push(`/projects/${projectId}/runs`)}
              className="text-xs text-primary hover:underline font-medium"
            >
              View all runs &rarr;
            </button>
          </div>

          <DataTable
            data={runs}
            onRowClick={(r) => router.push(`/projects/${projectId}/runs/${r.id}`)}
            emptyMessage="No evaluation runs executed yet. Launch your first evaluation run to benchmark agent accuracy and security defenses."
            columns={[
              {
                key: "id",
                header: "Run ID",
                render: (r) => <span className="font-mono text-xs text-text">{r.id.slice(0, 8)}</span>,
              },
              {
                key: "enforcement_mode",
                header: "Policy Mode",
                render: (r) => <StatusBadge status={r.enforcement_mode} />,
              },
              {
                key: "status",
                header: "Status",
                render: (r) => <StatusBadge status={r.status} />,
              },
              {
                key: "created_at",
                header: "Executed",
                render: (r) => (
                  <span className="text-xs text-text-muted">
                    {new Date(r.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                  </span>
                ),
              },
            ]}
          />
        </div>

        {/* Security Summary & Quick Stats (1 col) */}
        <div className="space-y-4">
          <h2 className="text-[15px] font-semibold text-text">Runtime Security Posture</h2>

          <div className="bg-surface border border-border rounded-card p-4 space-y-3">
            <div className="flex items-center justify-between text-xs pb-2 border-b border-border">
              <span className="text-text-muted">Pending Side-Effect Approvals</span>
              <span className="font-semibold text-warning font-mono">
                {overview?.pending_approvals_count ?? 0}
              </span>
            </div>
            <div className="flex items-center justify-between text-xs pb-2 border-b border-border">
              <span className="text-text-muted">Denied Calls (Last 7 Days)</span>
              <span className="font-semibold text-danger font-mono">
                {overview?.denied_tool_calls_7d ?? 0}
              </span>
            </div>
            <div className="flex items-center justify-between text-xs">
              <span className="text-text-muted">Session Taint Rate</span>
              <span className="font-semibold text-text font-mono">
                {overview?.taint_rate ? `${(overview.taint_rate * 100).toFixed(1)}%` : "0.0%"}
              </span>
            </div>
          </div>

          <h3 className="text-xs font-semibold uppercase tracking-wider text-text-muted pt-2">
            Recent Security Events
          </h3>
          <div className="space-y-2">
            {securityEvents.length === 0 ? (
              <div className="bg-surface border border-border rounded-card p-4 text-center text-xs text-text-muted">
                No security violations recorded.
              </div>
            ) : (
              securityEvents.slice(0, 4).map((ev: any) => (
                <div
                  key={ev.id}
                  className="bg-surface border border-border rounded p-2.5 text-xs flex items-start gap-2"
                >
                  <ShieldAlert className="w-4 h-4 text-danger flex-shrink-0 mt-0.5" />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between">
                      <span className="font-mono font-semibold text-text truncate">
                        {ev.event_type}
                      </span>
                      <span className="text-[10px] text-text-muted">
                        {new Date(ev.created_at).toLocaleTimeString()}
                      </span>
                    </div>
                    <p className="text-[11px] text-text-muted mt-0.5 truncate">
                      Session: {ev.session_id.slice(0, 8)} &middot; Mode: {ev.enforcement_mode}
                    </p>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </AppShell>
  );
}
