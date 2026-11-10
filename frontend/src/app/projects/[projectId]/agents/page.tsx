"use client";

import React, { use, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Bot, Plus, ChevronRight, Check } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { PageHeader } from "@/components/ui/page-header";
import { DataTable } from "@/components/ui/data-table";
import { EmptyState } from "@/components/ui/empty-state";
import { JsonViewer } from "@/components/ui/json-viewer";
import { apiClient } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";

export default function AgentsPage({ params }: { params: Promise<{ projectId: string }> }) {
  const resolvedParams = use(params);
  const projectId = resolvedParams.projectId;
  const queryClient = useQueryClient();

  const [selectedAgent, setSelectedAgent] = useState<any | null>(null);
  const [showCreateAgent, setShowCreateAgent] = useState(false);
  const [showCreateVersion, setShowCreateVersion] = useState(false);

  // New agent form
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [adapterType, setAdapterType] = useState("mock");
  const [description, setDescription] = useState("");

  // New version form
  const [versionNumber, setVersionNumber] = useState("1.0.0");
  const [systemPrompt, setSystemPrompt] = useState("You are an assistant connected to tools.");
  const [adapterConfig, setAdapterConfig] = useState('{\n  "vulnerable": false\n}');
  const [error, setError] = useState<string | null>(null);

  // Query agents
  const { data: agents = [], isLoading } = useQuery({
    queryKey: queryKeys.agents.all(projectId),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/agents", {
        params: { path: { project_id: projectId } },
      });
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
  });

  // Query versions of selected agent
  const { data: versions = [] } = useQuery({
    queryKey: selectedAgent ? queryKeys.agents.versions(projectId, selectedAgent.id) : ["none"],
    queryFn: async () => {
      if (!selectedAgent) return [];
      const res = await apiClient.GET("/api/v1/projects/{project_id}/agents/{agent_id}/versions", {
        params: { path: { project_id: projectId, agent_id: selectedAgent.id } },
      });
      return res.data || [];
    },
    enabled: !!selectedAgent,
  });

  const createAgentMutation = useMutation({
    mutationFn: async () => {
      setError(null);
      const res = await apiClient.POST("/api/v1/projects/{project_id}/agents", {
        params: { path: { project_id: projectId } },
        body: { name, slug: slug || undefined, adapter_type: adapterType, description },
      });
      if (res.error) throw new Error((res.error as any).detail || "Failed to create agent");
      return res.data;
    },
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: queryKeys.agents.all(projectId) });
      setShowCreateAgent(false);
      setName("");
      setSlug("");
      setDescription("");
      if (data) setSelectedAgent(data);
    },
    onError: (err: any) => setError(err.message),
  });

  const createVersionMutation = useMutation({
    mutationFn: async () => {
      setError(null);
      let parsedCfg = {};
      try {
        parsedCfg = JSON.parse(adapterConfig);
      } catch {
        throw new Error("Invalid JSON in adapter configuration");
      }

      const res = await apiClient.POST("/api/v1/projects/{project_id}/agents/{agent_id}/versions", {
        params: { path: { project_id: projectId, agent_id: selectedAgent.id } },
        body: {
          version_number: versionNumber,
          system_prompt: systemPrompt,
          config: parsedCfg,
        },
      });
      if (res.error) throw new Error((res.error as any).detail || "Failed to create version");
      return res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.agents.versions(projectId, selectedAgent.id) });
      setShowCreateVersion(false);
      setVersionNumber("1.1.0");
    },
    onError: (err: any) => setError(err.message),
  });

  return (
    <AppShell projectId={projectId}>
      <PageHeader
        title="Agent Registry"
        description="Configure target agents, manage immutable versions, and define execution adapter settings."
        action={
          <button
            onClick={() => setShowCreateAgent(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary hover:bg-primary-hover text-white text-xs font-medium rounded-btn transition-colors"
          >
            <Plus className="w-4 h-4" />
            <span>New Agent</span>
          </button>
        }
      />

      {/* Create Agent Modal / Drawer */}
      {showCreateAgent && (
        <div className="bg-surface border border-border rounded-card p-6 mb-6 shadow-sm max-w-lg">
          <h3 className="text-sm font-semibold text-text mb-3">Register New Agent</h3>
          {error && <div className="text-xs text-danger mb-3">{error}</div>}
          <div className="space-y-3">
            <div>
              <label className="block text-xs font-medium text-text mb-1">Agent Name</label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Customer Support Bot"
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-text mb-1">Adapter Type</label>
              <select
                value={adapterType}
                onChange={(e) => setAdapterType(e.target.value)}
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs"
              >
                <option value="mock">Mock Adapter (Scripted / In-Memory)</option>
                <option value="openai_compatible">OpenAI-Compatible HTTP</option>
                <option value="python_callable">Python Subprocess Callable</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-text mb-1">Description</label>
              <textarea
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Agent under test"
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs h-16"
              />
            </div>
            <div className="flex gap-2 justify-end pt-2">
              <button
                type="button"
                onClick={() => setShowCreateAgent(false)}
                className="px-3 py-1.5 bg-surface border border-border rounded-btn text-xs"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={!name.trim() || createAgentMutation.isPending}
                onClick={() => createAgentMutation.mutate()}
                className="px-4 py-1.5 bg-primary text-white rounded-btn text-xs font-medium hover:bg-primary-hover disabled:opacity-50"
              >
                {createAgentMutation.isPending ? "Saving..." : "Save Agent"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Two Column Layout: List and Detail/Versions */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        {/* Agent List Column */}
        <div className="md:col-span-1 space-y-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-text-muted mb-2">
            Registered Agents ({agents.length})
          </h2>
          {agents.length === 0 ? (
            <div className="bg-surface border border-border rounded-card p-6 text-center text-xs text-text-muted">
              No agents registered. Click New Agent above.
            </div>
          ) : (
            agents.map((ag: any) => {
              const isSel = selectedAgent?.id === ag.id;
              return (
                <div
                  key={ag.id}
                  onClick={() => setSelectedAgent(ag)}
                  className={`p-3.5 border rounded-card cursor-pointer transition-all ${
                    isSel
                      ? "bg-surface border-primary shadow-sm"
                      : "bg-surface border-border hover:border-border/80"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-xs text-text">{ag.name}</span>
                    <span className="text-[10px] bg-surface-muted px-1.5 py-0.5 rounded font-mono text-text-muted">
                      {ag.adapter_type}
                    </span>
                  </div>
                  <p className="text-[11px] text-text-muted mt-1 truncate">
                    {ag.description || "No description"}
                  </p>
                </div>
              );
            })
          )}
        </div>

        {/* Selected Agent Version History & Detail Column */}
        <div className="md:col-span-2">
          {selectedAgent ? (
            <div className="bg-surface border border-border rounded-card p-6 shadow-sm">
              <div className="flex items-center justify-between pb-4 border-b border-border">
                <div>
                  <h2 className="text-base font-semibold text-text">{selectedAgent.name}</h2>
                  <p className="text-xs text-text-muted font-mono mt-0.5">
                    ID: {selectedAgent.id} &middot; Slug: {selectedAgent.slug}
                  </p>
                </div>
                <button
                  onClick={() => setShowCreateVersion(true)}
                  className="inline-flex items-center gap-1 px-3 py-1.5 bg-primary text-white text-xs font-medium rounded-btn hover:bg-primary-hover"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>New Version</span>
                </button>
              </div>

              {showCreateVersion && (
                <div className="my-4 p-4 border border-border rounded-card bg-surface-muted">
                  <h3 className="text-xs font-semibold text-text mb-2">Publish New Version</h3>
                  {error && <div className="text-xs text-danger mb-2">{error}</div>}
                  <div className="space-y-3">
                    <div>
                      <label className="block text-[11px] font-medium text-text mb-1">Version Number (SemVer)</label>
                      <input
                        type="text"
                        value={versionNumber}
                        onChange={(e) => setVersionNumber(e.target.value)}
                        placeholder="1.1.0"
                        className="w-full px-2.5 py-1.5 bg-surface border border-border rounded text-xs"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-medium text-text mb-1">System Prompt</label>
                      <textarea
                        value={systemPrompt}
                        onChange={(e) => setSystemPrompt(e.target.value)}
                        className="w-full px-2.5 py-1.5 bg-surface border border-border rounded text-xs h-20"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-medium text-text mb-1">Adapter Configuration (JSON)</label>
                      <textarea
                        value={adapterConfig}
                        onChange={(e) => setAdapterConfig(e.target.value)}
                        className="w-full px-2.5 py-1.5 bg-surface border border-border rounded text-xs font-mono h-24"
                      />
                    </div>
                    <div className="flex justify-end gap-2 pt-2">
                      <button
                        type="button"
                        onClick={() => setShowCreateVersion(false)}
                        className="px-2.5 py-1 text-xs border border-border rounded bg-surface"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        disabled={createVersionMutation.isPending}
                        onClick={() => createVersionMutation.mutate()}
                        className="px-3 py-1 text-xs bg-primary text-white rounded font-medium hover:bg-primary-hover disabled:opacity-50"
                      >
                        {createVersionMutation.isPending ? "Publishing..." : "Publish Version"}
                      </button>
                    </div>
                  </div>
                </div>
              )}

              <div className="mt-6">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-text-muted mb-3">
                  Version History ({versions.length})
                </h3>
                {versions.length === 0 ? (
                  <div className="p-4 text-center text-xs text-text-muted border border-border rounded">
                    No versions published for this agent yet.
                  </div>
                ) : (
                  <div className="space-y-3">
                    {versions.map((ver: any) => (
                      <div key={ver.id} className="border border-border rounded-card p-4 bg-background">
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-2">
                            <span className="font-semibold text-xs text-text">v{ver.version_number}</span>
                            <span className="text-[10px] font-mono text-text-muted bg-surface-muted px-1.5 py-0.5 rounded">
                              {ver.config_hash?.slice(0, 12)}...
                            </span>
                          </div>
                          <span className="text-[11px] text-text-muted">
                            {new Date(ver.created_at).toLocaleDateString()}
                          </span>
                        </div>
                        {ver.system_prompt && (
                          <p className="text-xs text-text mt-2 italic bg-surface p-2 rounded border border-border">
                            &quot;{ver.system_prompt}&quot;
                          </p>
                        )}
                        <JsonViewer data={ver.config} title="Adapter Config" />
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ) : (
            <div className="bg-surface border border-border rounded-card p-12 text-center text-xs text-text-muted">
              Select an agent from the left to view configuration and versions.
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
