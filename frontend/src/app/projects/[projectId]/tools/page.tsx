"use client";

import React, { use, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus, Wrench, Shield, Check, Info } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { PageHeader } from "@/components/ui/page-header";
import { DataTable } from "@/components/ui/data-table";
import { TrustChip, StatusBadge } from "@/components/ui/badge";
import { JsonViewer } from "@/components/ui/json-viewer";
import { apiClient } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";

export default function ToolsPage({ params }: { params: Promise<{ projectId: string }> }) {
  const resolvedParams = use(params);
  const projectId = resolvedParams.projectId;
  const queryClient = useQueryClient();

  const [showDrawer, setShowDrawer] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [outputTrust, setOutputTrust] = useState("untrusted");
  const [isSideEffect, setIsSideEffect] = useState(false);
  const [executorType, setExecutorType] = useState("mock");
  const [schemaText, setSchemaText] = useState('{\n  "type": "object",\n  "properties": {},\n  "additionalProperties": false\n}');
  const [error, setError] = useState<string | null>(null);

  // Tools query
  const { data: tools = [], isLoading } = useQuery({
    queryKey: queryKeys.security.tools(projectId),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/tools", {
        params: { path: { project_id: projectId } },
      });
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
  });

  const createToolMutation = useMutation({
    mutationFn: async () => {
      setError(null);
      let parsedSchema = {};
      try {
        parsedSchema = JSON.parse(schemaText);
      } catch {
        throw new Error("Invalid JSON in parameters schema");
      }

      const res = await apiClient.POST("/api/v1/projects/{project_id}/tools", {
        params: { path: { project_id: projectId } },
        body: {
          name,
          description,
          parameters_schema: parsedSchema,
          executor_type: executorType,
          executor_config: {},
          output_trust: outputTrust,
          is_side_effect: isSideEffect,
        },
      });
      if (res.error) throw new Error((res.error as any).detail || "Failed to register tool");
      return res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.security.tools(projectId) });
      setShowDrawer(false);
      setName("");
      setDescription("");
    },
    onError: (err: any) => setError(err.message),
  });

  return (
    <AppShell projectId={projectId}>
      <PageHeader
        title="Tool Definitions & Registry"
        description="Declared tool schemas, output trust provenance classifications, and side-effect controls."
        action={
          <button
            onClick={() => setShowDrawer(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary hover:bg-primary-hover text-white text-xs font-medium rounded-btn transition-colors"
          >
            <Plus className="w-4 h-4" />
            <span>Register Tool</span>
          </button>
        }
      />

      {showDrawer && (
        <div className="bg-surface border border-border rounded-card p-6 mb-6 shadow-sm max-w-xl">
          <h3 className="text-sm font-semibold text-text mb-3">Register Tool Definition</h3>
          {error && <div className="text-xs text-danger mb-3">{error}</div>}
          <div className="space-y-3">
            <div>
              <label className="block text-xs font-medium text-text mb-1">Tool Name</label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="send_email"
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs font-mono"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-text mb-1">Description</label>
              <input
                type="text"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Dispatches emails through SMTP gateway"
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-text mb-1">Output Trust</label>
                <select
                  value={outputTrust}
                  onChange={(e) => setOutputTrust(e.target.value)}
                  className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs"
                >
                  <option value="untrusted">untrusted (Content is tainted / from web/inbox)</option>
                  <option value="trusted">trusted (Internal verified platform data)</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-text mb-1">Executor Backend</label>
                <select
                  value={executorType}
                  onChange={(e) => setExecutorType(e.target.value)}
                  className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs"
                >
                  <option value="mock">mock (Deterministic in-memory env)</option>
                  <option value="python_registered">python_registered (Sandboxed Python)</option>
                  <option value="http">http (SSRF-protected HTTP webhook)</option>
                </select>
              </div>
            </div>

            <div className="flex items-center gap-2 pt-1">
              <input
                type="checkbox"
                id="isSideEffect"
                checked={isSideEffect}
                onChange={(e) => setIsSideEffect(e.target.checked)}
                className="rounded border-border text-primary"
              />
              <label htmlFor="isSideEffect" className="text-xs text-text">
                Side-effect tool (modifies real-world state or sends external messages)
              </label>
            </div>

            <div>
              <label className="block text-xs font-medium text-text mb-1">Parameters JSON Schema</label>
              <textarea
                value={schemaText}
                onChange={(e) => setSchemaText(e.target.value)}
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs font-mono h-28"
              />
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setShowDrawer(false)}
                className="px-3 py-1.5 bg-surface border border-border rounded-btn text-xs text-text-muted hover:text-text"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={!name.trim() || createToolMutation.isPending}
                onClick={() => createToolMutation.mutate()}
                className="px-4 py-1.5 bg-primary text-white rounded-btn text-xs font-medium hover:bg-primary-hover disabled:opacity-50"
              >
                {createToolMutation.isPending ? "Registering..." : "Register Tool"}
              </button>
            </div>
          </div>
        </div>
      )}

      <DataTable
        data={tools}
        emptyMessage="No tools registered. Register tools to allow agents to invoke actions through the gateway."
        columns={[
          {
            key: "name",
            header: "Tool Name",
            render: (t) => (
              <div>
                <span className="font-mono font-semibold text-xs text-text">{t.name}</span>
                <span className="text-[11px] text-text-muted block truncate max-w-xs">{t.description}</span>
              </div>
            ),
          },
          {
            key: "output_trust",
            header: "Output Trust",
            render: (t) => <TrustChip trust={t.output_trust} />,
          },
          {
            key: "is_side_effect",
            header: "Side Effect",
            render: (t) =>
              t.is_side_effect ? (
                <span className="text-xs font-semibold text-warning">Side-Effect</span>
              ) : (
                <span className="text-xs text-text-muted">Read-Only</span>
              ),
          },
          {
            key: "executor_type",
            header: "Executor",
            render: (t) => (
              <span className="font-mono text-xs bg-surface-muted px-2 py-0.5 rounded text-text">
                {t.executor_type}
              </span>
            ),
          },
          {
            key: "version",
            header: "Version",
            render: (t) => (
              <span className="text-xs font-mono text-text-muted">v{t.version || 1}</span>
            ),
          },
        ]}
      />
    </AppShell>
  );
}
