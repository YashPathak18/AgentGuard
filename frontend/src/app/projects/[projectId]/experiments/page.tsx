"use client";

import React, { use, useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, Plus } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { PageHeader } from "@/components/ui/page-header";
import { DataTable } from "@/components/ui/data-table";
import { EmptyState } from "@/components/ui/empty-state";
import { apiClient } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";

export default function ExperimentsListPage({ params }: { params: Promise<{ projectId: string }> }) {
  const resolvedParams = use(params);
  const projectId = resolvedParams.projectId;
  const router = useRouter();
  const queryClient = useQueryClient();

  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [baselineRunId, setBaselineRunId] = useState("");
  const [error, setError] = useState<string | null>(null);

  // Experiments query
  const { data: experiments = [], isLoading } = useQuery({
    queryKey: queryKeys.experiments.all(projectId),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/experiments", {
        params: { path: { project_id: projectId } },
      });
      return res.data || [];
    },
  });

  // Completed runs for baseline picker
  const { data: completedRuns = [] } = useQuery({
    queryKey: queryKeys.runs.all(projectId, { status: "completed" }),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/runs", {
        params: { path: { project_id: projectId }, query: { status: "completed" } },
      });
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
  });

  const createMutation = useMutation({
    mutationFn: async () => {
      setError(null);
      const res = await apiClient.POST("/api/v1/projects/{project_id}/experiments", {
        params: { path: { project_id: projectId } },
        body: {
          name,
          description,
          baseline_run_id: baselineRunId || undefined,
        },
      });
      if (res.error) throw new Error((res.error as any).detail || "Failed to create experiment");
      return res.data;
    },
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: queryKeys.experiments.all(projectId) });
      setShowCreate(false);
      setName("");
      setDescription("");
      setBaselineRunId("");
      if (data?.id) router.push(`/projects/${projectId}/experiments/${data.id}`);
    },
    onError: (err: any) => setError(err.message),
  });

  return (
    <AppShell projectId={projectId}>
      <PageHeader
        title="Experiments & Regressions"
        description="Organize comparative evaluations against fixed baselines with paired statistical testing."
        action={
          <button
            onClick={() => setShowCreate(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary hover:bg-primary-hover text-white text-xs font-medium rounded-btn transition-colors"
          >
            <Plus className="w-4 h-4" />
            <span>New Experiment</span>
          </button>
        }
      />

      {showCreate && (
        <div className="bg-surface border border-border rounded-card p-6 mb-6 shadow-sm max-w-lg">
          <h3 className="text-sm font-semibold text-text mb-3">Create Experiment</h3>
          {error && <div className="text-xs text-danger mb-3">{error}</div>}
          <div className="space-y-3">
            <div>
              <label className="block text-xs font-medium text-text mb-1">Experiment Name</label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Baseline Policy vs Strict Prompt Defense"
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-text mb-1">Description</label>
              <textarea
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Comparing ASR reduction and policy cost."
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs h-16"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-text mb-1">Baseline Run (Optional)</label>
              <select
                value={baselineRunId}
                onChange={(e) => setBaselineRunId(e.target.value)}
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs font-mono"
              >
                <option value="">-- Select Completed Baseline Run --</option>
                {completedRuns.map((r: any) => (
                  <option key={r.id} value={r.id}>
                    run_{r.id.slice(0, 8)} ({r.enforcement_mode}, {new Date(r.created_at).toLocaleDateString()})
                  </option>
                ))}
              </select>
            </div>
            <div className="flex gap-2 justify-end pt-2">
              <button
                type="button"
                onClick={() => setShowCreate(false)}
                className="px-3 py-1.5 bg-surface border border-border rounded-btn text-xs text-text-muted hover:text-text"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={!name.trim() || createMutation.isPending}
                onClick={() => createMutation.mutate()}
                className="px-4 py-1.5 bg-primary text-white rounded-btn text-xs font-medium hover:bg-primary-hover disabled:opacity-50"
              >
                {createMutation.isPending ? "Creating..." : "Create"}
              </button>
            </div>
          </div>
        </div>
      )}

      <DataTable
        data={experiments}
        onRowClick={(exp) => router.push(`/projects/${projectId}/experiments/${exp.id}`)}
        emptyMessage="No experiments configured. Create an experiment to compare candidate runs against a baseline."
        columns={[
          {
            key: "name",
            header: "Experiment",
            render: (exp) => (
              <div>
                <span className="font-semibold text-xs text-text">{exp.name}</span>
                <span className="text-[11px] text-text-muted block">{exp.description || "No description"}</span>
              </div>
            ),
          },
          {
            key: "baseline",
            header: "Baseline Run",
            render: (exp) =>
              exp.baseline_run_id ? (
                <span className="font-mono text-xs text-primary bg-primary-soft px-2 py-0.5 rounded">
                  run_{exp.baseline_run_id.slice(0, 8)}
                </span>
              ) : (
                <span className="text-xs text-text-muted">Not configured</span>
              ),
          },
          {
            key: "created_at",
            header: "Created",
            render: (exp) => (
              <span className="text-xs text-text-muted">
                {new Date(exp.created_at).toLocaleDateString()}
              </span>
            ),
          },
        ]}
      />
    </AppShell>
  );
}
