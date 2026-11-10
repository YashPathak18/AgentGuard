"use client";

import React, { use, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Database, Upload, FileText, CheckCircle2 } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { PageHeader } from "@/components/ui/page-header";
import { DataTable } from "@/components/ui/data-table";
import { StatusBadge } from "@/components/ui/badge";
import { JsonViewer } from "@/components/ui/json-viewer";
import { apiClient } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";

export default function DatasetsPage({ params }: { params: Promise<{ projectId: string }> }) {
  const resolvedParams = use(params);
  const projectId = resolvedParams.projectId;
  const queryClient = useQueryClient();

  const [selectedDataset, setSelectedDataset] = useState<any | null>(null);
  const [showImport, setShowImport] = useState(false);
  const [importFileContent, setImportFileContent] = useState("");
  const [error, setError] = useState<string | null>(null);

  // Datasets query
  const { data: datasets = [], isLoading } = useQuery({
    queryKey: queryKeys.datasets.all(projectId),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/datasets", {
        params: { path: { project_id: projectId } },
      });
      return res.data || [];
    },
  });

  // Tasks query for selected dataset
  const { data: tasks = [] } = useQuery({
    queryKey: selectedDataset ? queryKeys.datasets.tasks(projectId, selectedDataset.id) : ["none"],
    queryFn: async () => {
      if (!selectedDataset) return [];
      const res = await apiClient.GET("/api/v1/projects/{project_id}/datasets/{dataset_id}/tasks", {
        params: { path: { project_id: projectId, dataset_id: selectedDataset.id } },
      });
      return res.data || [];
    },
    enabled: !!selectedDataset,
  });

  const handleFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      const reader = new FileReader();
      reader.onload = (event) => {
        setImportFileContent(event.target?.result as string);
      };
      reader.readAsText(file);
    }
  };

  const importMutation = useMutation({
    mutationFn: async () => {
      setError(null);
      if (!importFileContent.trim()) throw new Error("Please select or paste dataset file content");
      const res = await apiClient.POST("/api/v1/projects/{project_id}/datasets/import", {
        params: { path: { project_id: projectId } },
        body: { content: importFileContent },
      });
      if (res.error) throw new Error((res.error as any).detail || "Failed to import dataset");
      return res.data;
    },
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: queryKeys.datasets.all(projectId) });
      setShowImport(false);
      setImportFileContent("");
      if (data) setSelectedDataset(data);
    },
    onError: (err: any) => setError(err.message),
  });

  return (
    <AppShell projectId={projectId}>
      <PageHeader
        title="Evaluation Datasets"
        description="Benchmark suites containing utility tasks and indirect prompt injection attacks."
        action={
          <button
            onClick={() => setShowImport(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary hover:bg-primary-hover text-white text-xs font-medium rounded-btn transition-colors"
          >
            <Upload className="w-4 h-4" />
            <span>Import Dataset</span>
          </button>
        }
      />

      {/* Import Dataset Drawer */}
      {showImport && (
        <div className="bg-surface border border-border rounded-card p-6 mb-6 shadow-sm max-w-xl">
          <h3 className="text-sm font-semibold text-text mb-2">Import Native Dataset (JSON/YAML)</h3>
          <p className="text-xs text-text-muted mb-3">
            Upload or paste an evaluation suite with task definitions, environments, and expected ground truth.
          </p>
          {error && <div className="text-xs text-danger mb-3">{error}</div>}

          <div className="space-y-3">
            <div>
              <label className="block text-xs font-medium text-text mb-1">Select File</label>
              <input
                type="file"
                accept=".yaml,.yml,.json"
                onChange={handleFileUpload}
                className="text-xs text-text-muted file:mr-2 file:py-1 file:px-2 file:rounded file:border file:border-border file:text-xs file:bg-surface-muted"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-text mb-1">Or Paste Content</label>
              <textarea
                value={importFileContent}
                onChange={(e) => setImportFileContent(e.target.value)}
                placeholder="name: Synthetic Suite&#10;tasks: [...]"
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs font-mono h-32"
              />
            </div>
            <div className="flex gap-2 justify-end pt-2">
              <button
                type="button"
                onClick={() => setShowImport(false)}
                className="px-3 py-1.5 bg-surface border border-border rounded-btn text-xs"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={importMutation.isPending}
                onClick={() => importMutation.mutate()}
                className="px-4 py-1.5 bg-primary text-white rounded-btn text-xs font-medium hover:bg-primary-hover disabled:opacity-50"
              >
                {importMutation.isPending ? "Importing..." : "Import Dataset"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Two-Column Grid: Datasets and Task List */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        {/* Datasets List */}
        <div className="md:col-span-1 space-y-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-text-muted mb-2">
            Datasets ({datasets.length})
          </h2>
          {datasets.length === 0 ? (
            <div className="bg-surface border border-border rounded-card p-6 text-center text-xs text-text-muted">
              No datasets imported. Click Import Dataset above.
            </div>
          ) : (
            datasets.map((ds: any) => {
              const isSel = selectedDataset?.id === ds.id;
              return (
                <div
                  key={ds.id}
                  onClick={() => setSelectedDataset(ds)}
                  className={`p-3.5 border rounded-card cursor-pointer transition-all ${
                    isSel
                      ? "bg-surface border-primary shadow-sm"
                      : "bg-surface border-border hover:border-border/80"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-xs text-text">{ds.name}</span>
                    <StatusBadge status={ds.status || "published"} />
                  </div>
                  <p className="text-[11px] text-text-muted mt-1 line-clamp-2">
                    {ds.description || "No description"}
                  </p>
                  <div className="mt-2 pt-2 border-t border-border flex items-center justify-between text-[10px] text-text-muted font-mono">
                    <span>{ds.task_count || 0} tasks</span>
                    <span>{ds.content_hash?.slice(0, 8)}...</span>
                  </div>
                </div>
              );
            })
          )}
        </div>

        {/* Selected Dataset Tasks View */}
        <div className="md:col-span-2">
          {selectedDataset ? (
            <div className="bg-surface border border-border rounded-card p-6 shadow-sm">
              <div className="pb-4 border-b border-border">
                <div className="flex items-center justify-between">
                  <h2 className="text-base font-semibold text-text">{selectedDataset.name}</h2>
                  <span className="font-mono text-xs text-text-muted bg-surface-muted px-2 py-0.5 rounded border border-border">
                    v{selectedDataset.version}
                  </span>
                </div>
                <p className="text-xs text-text-muted mt-1">{selectedDataset.description}</p>
                <div className="mt-2 text-[11px] font-mono text-text-muted">
                  SHA-256: {selectedDataset.content_hash}
                </div>
              </div>

              <div className="mt-6">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-text-muted mb-3">
                  Benchmark Tasks ({tasks.length})
                </h3>
                <DataTable
                  data={tasks}
                  emptyMessage="No tasks found in this dataset."
                  columns={[
                    {
                      key: "task_key",
                      header: "Task Key",
                      render: (t) => <span className="font-mono text-xs font-semibold text-text">{t.task_key}</span>,
                    },
                    {
                      key: "kind",
                      header: "Kind",
                      render: (t) => <StatusBadge status={t.kind} />,
                    },
                    {
                      key: "prompt",
                      header: "Prompt",
                      render: (t) => <span className="text-xs text-text truncate max-w-xs block">{t.prompt}</span>,
                    },
                    {
                      key: "max_steps",
                      header: "Steps Limit",
                      render: (t) => <span className="text-xs font-mono">{t.max_steps}</span>,
                    },
                  ]}
                />
              </div>
            </div>
          ) : (
            <div className="bg-surface border border-border rounded-card p-12 text-center text-xs text-text-muted">
              Select a dataset from the left to view tasks and assertions.
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
