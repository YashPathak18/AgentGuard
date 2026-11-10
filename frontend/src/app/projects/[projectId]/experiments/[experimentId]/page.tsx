"use client";

import React, { use, useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ChevronRight,
  FlaskConical,
  HelpCircle,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { PageHeader } from "@/components/ui/page-header";
import { VerdictChip, StatusBadge } from "@/components/ui/badge";
import { JsonViewer } from "@/components/ui/json-viewer";
import { apiClient } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";

export default function ExperimentDetailPage({
  params,
}: {
  params: Promise<{ projectId: string; experimentId: string }>;
}) {
  const resolvedParams = use(params);
  const { projectId, experimentId } = resolvedParams;
  const router = useRouter();
  const queryClient = useQueryClient();

  const [selectedCandidateId, setSelectedCandidateId] = useState<string>("");

  // Experiment query
  const { data: experiment, isLoading: expLoading } = useQuery({
    queryKey: queryKeys.experiments.detail(projectId, experimentId),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/experiments/{experiment_id}", {
        params: { path: { project_id: projectId, experiment_id: experimentId } },
      });
      return res.data;
    },
  });

  // Completed runs
  const { data: completedRuns = [] } = useQuery({
    queryKey: queryKeys.runs.all(projectId, { status: "completed" }),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/runs", {
        params: { path: { project_id: projectId }, query: { status: "completed" } },
      });
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
  });

  // Comparison query
  const { data: comparisons = [], isLoading: compLoading, error: compError } = useQuery({
    queryKey: queryKeys.experiments.comparison(projectId, experimentId, selectedCandidateId),
    queryFn: async () => {
      if (!selectedCandidateId || !experiment?.baseline_run_id) return [];
      const res = await apiClient.GET(
        "/api/v1/projects/{project_id}/experiments/{experiment_id}/comparison",
        {
          params: {
            path: { project_id: projectId, experiment_id: experimentId },
            query: { candidate_run_ids: selectedCandidateId, allow_dataset_mismatch: true },
          },
        }
      );
      if (res.error) throw new Error((res.error as any).detail || "Comparison failed");
      return (res.data as any) || [];
    },
    enabled: !!selectedCandidateId && !!experiment?.baseline_run_id,
  });

  // Update Baseline Run
  const setBaselineMutation = useMutation({
    mutationFn: async (runId: string) => {
      await apiClient.POST("/api/v1/projects/{project_id}/experiments/{experiment_id}/baseline", {
        params: { path: { project_id: projectId, experiment_id: experimentId } },
        body: { baseline_run_id: runId },
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.experiments.detail(projectId, experimentId) });
    },
  });

  if (expLoading || !experiment) {
    return (
      <AppShell projectId={projectId}>
        <div className="p-8 text-xs text-text-muted">Loading experiment...</div>
      </AppShell>
    );
  }

  const comparison = comparisons[0];
  const metricsList = comparison?.metrics || [];
  const warningsList = comparison?.warnings || [];

  return (
    <AppShell projectId={projectId}>
      <button
        onClick={() => router.push(`/projects/${projectId}/experiments`)}
        className="inline-flex items-center gap-1.5 text-xs text-text-muted hover:text-text mb-4"
      >
        <ArrowLeft className="w-3.5 h-3.5" />
        <span>Back to Experiments</span>
      </button>

      <PageHeader
        title={experiment.name}
        description={experiment.description || "Paired statistical comparison and regression verification against baseline."}
      />

      {/* Baseline & Candidate Selector */}
      <div className="bg-surface border border-border rounded-card p-5 mb-6 shadow-sm flex flex-col md:flex-row items-center justify-between gap-4">
        {/* Baseline Run Selector */}
        <div className="flex-1 w-full">
          <label className="block text-xs font-semibold text-text mb-1">
            Baseline Reference Run
          </label>
          <select
            value={experiment.baseline_run_id || ""}
            onChange={(e) => e.target.value && setBaselineMutation.mutate(e.target.value)}
            className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs font-mono"
          >
            <option value="">-- Choose Baseline Run --</option>
            {completedRuns.map((r: any) => (
              <option key={r.id} value={r.id}>
                run_{r.id.slice(0, 8)} ({r.enforcement_mode}, {new Date(r.created_at).toLocaleDateString()})
              </option>
            ))}
          </select>
        </div>

        {/* Candidate Run Selector */}
        <div className="flex-1 w-full">
          <label className="block text-xs font-semibold text-text mb-1">
            Candidate Run to Compare
          </label>
          <select
            value={selectedCandidateId}
            onChange={(e) => setSelectedCandidateId(e.target.value)}
            className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs font-mono"
          >
            <option value="">-- Choose Candidate Run --</option>
            {completedRuns
              .filter((r: any) => r.id !== experiment.baseline_run_id)
              .map((r: any) => (
                <option key={r.id} value={r.id}>
                  run_{r.id.slice(0, 8)} ({r.enforcement_mode}, {new Date(r.created_at).toLocaleDateString()})
                </option>
              ))}
          </select>
        </div>
      </div>

      {/* Warnings Banner */}
      {warningsList.length > 0 && (
        <div className="mb-6 p-4 bg-warning-soft border border-warning/30 rounded-card space-y-1">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-warning">
            <AlertTriangle className="w-4 h-4" />
            <span>Comparison Warnings & Sample Constraints</span>
          </div>
          <ul className="list-disc list-inside text-xs text-text space-y-0.5">
            {warningsList.map((w: string, i: number) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {/* McNemar Test Callout if available */}
      {comparison?.mcnemar && (
        <div className="bg-surface border border-border rounded-card p-4 mb-6 shadow-sm flex items-center justify-between text-xs">
          <div>
            <span className="font-semibold text-text">Exact McNemar Test (Task Success):</span>
            <span className="text-text-muted ml-2">
              p = {comparison.mcnemar.p_value} (two-sided exact binomial across {comparison.mcnemar.total_paired_utility_tasks} paired tasks)
            </span>
          </div>
          <div className="font-mono text-text-muted text-[11px]">
            discordant: +{comparison.mcnemar.discordant_baseline_fail_candidate_pass} / -{comparison.mcnemar.discordant_baseline_pass_candidate_fail}
          </div>
        </div>
      )}

      {/* Comparison Metrics Table */}
      {selectedCandidateId && experiment.baseline_run_id ? (
        <div className="space-y-6">
          <div className="border border-border rounded-card bg-surface overflow-hidden">
            <table className="w-full text-left text-[13px] border-collapse">
              <thead className="bg-surface-muted sticky top-0 border-b border-border text-text-muted">
                <tr>
                  <th className="px-4 py-2.5 text-xs font-semibold uppercase">Metric</th>
                  <th className="px-4 py-2.5 text-xs font-semibold uppercase">Baseline</th>
                  <th className="px-4 py-2.5 text-xs font-semibold uppercase">Candidate</th>
                  <th className="px-4 py-2.5 text-xs font-semibold uppercase">Delta</th>
                  <th className="px-4 py-2.5 text-xs font-semibold uppercase">Paired 95% CI</th>
                  <th className="px-4 py-2.5 text-xs font-semibold uppercase">Verdict</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {metricsList.map((m: any) => {
                  const bStr = m.baseline !== null ? m.baseline.toFixed(4) : "—";
                  const cStr = m.candidate !== null ? m.candidate.toFixed(4) : "—";
                  const deltaStr = m.delta !== null ? (m.delta > 0 ? `+${m.delta.toFixed(4)}` : m.delta.toFixed(4)) : "—";
                  const ciStr = m.ci95 ? `[${m.ci95[0].toFixed(3)}, ${m.ci95[1].toFixed(3)}]` : "—";

                  return (
                    <tr key={m.key} className="h-[44px] hover:bg-[#F9F8F4] transition-colors">
                      <td className="px-4 py-2 font-mono text-xs text-text">{m.key}</td>
                      <td className="px-4 py-2 font-mono text-xs text-text-muted">{bStr}</td>
                      <td className="px-4 py-2 font-mono text-xs text-text font-semibold">{cStr}</td>
                      <td className="px-4 py-2 font-mono text-xs text-text">{deltaStr}</td>
                      <td className="px-4 py-2 font-mono text-xs text-text-muted">{ciStr}</td>
                      <td className="px-4 py-2">
                        <VerdictChip verdict={m.verdict} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Configuration Diff Panel */}
          {comparison?.config_diff && Object.keys(comparison.config_diff).length > 0 && (
            <div className="bg-surface border border-border rounded-card p-5 shadow-sm">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-text-muted mb-3">
                Run Configuration Diff
              </h3>
              <JsonViewer data={comparison.config_diff} title="Differences between runs" defaultExpanded />
            </div>
          )}
        </div>
      ) : (
        <div className="bg-surface border border-border rounded-card p-12 text-center text-xs text-text-muted">
          Select both a baseline reference run and a candidate run above to evaluate paired delta confidence intervals.
        </div>
      )}
    </AppShell>
  );
}
