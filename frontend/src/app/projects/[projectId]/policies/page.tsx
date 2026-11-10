"use client";

import React, { useState } from "react";
import { useParams } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { client } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";
import { AppShell } from "@/components/layout/app-shell";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/ui/empty-state";
import { StatusBadge, DecisionChip } from "@/components/ui/badge";
import { JsonViewer } from "@/components/ui/json-viewer";
import {
  ShieldAlert,
  Play,
  Upload,
  Plus,
  CheckCircle2,
  AlertTriangle,
  Lock,
  Eye,
  X,
  Code2,
} from "lucide-react";

export default function PoliciesPage() {
  const params = useParams();
  const projectId = params.projectId as string;
  const queryClient = useQueryClient();

  const [selectedPolicyId, setSelectedPolicyId] = useState<string | null>(null);
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [showPublishModal, setShowPublishModal] = useState(false);

  // Simulation state
  const [simToolName, setSimToolName] = useState("bash");
  const [simArgsText, setSimArgsText] = useState('{\n  "command": "cat /etc/passwd"\n}');
  const [simSessionTainted, setSimSessionTainted] = useState(false);
  const [simUntrustedArg, setSimUntrustedArg] = useState(false);
  const [simResult, setSimResult] = useState<any | null>(null);
  const [simError, setSimError] = useState<string | null>(null);

  // New policy form
  const [newPolicyName, setNewPolicyName] = useState("");
  const [newPolicyDesc, setNewPolicyDesc] = useState("");
  const [newDefaultAction, setNewDefaultAction] = useState<"deny" | "allow">("deny");
  const [newRulesJson, setNewRulesJson] = useState(`[
  {
    "name": "Block dangerous bash commands",
    "description": "Deny shell executions",
    "action": "deny",
    "reason_code": "SHELL_EXEC_PROHIBITED",
    "conditions": [
      { "field": "tool_name", "operator": "eq", "value": "bash" }
    ]
  }
]`);

  // Query policies
  const { data: policiesData, isLoading } = useQuery({
    queryKey: queryKeys.security.policies(projectId),
    queryFn: async () => {
      const res = await client.GET("/api/v1/projects/{project_id}/policies", {
        params: { path: { project_id: projectId } },
      });
      if (res.error) throw new Error("Failed to load policies");
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
  });

  const policies = policiesData || [];
  const selectedPolicy = policies.find((p: any) => p.id === selectedPolicyId) || policies[0] || null;

  // Create mutation
  const createMutation = useMutation({
    mutationFn: async () => {
      let parsedRules = [];
      try {
        parsedRules = JSON.parse(newRulesJson);
      } catch (e: any) {
        throw new Error("Rules must be valid JSON: " + e.message);
      }
      const res = await client.POST("/api/v1/projects/{project_id}/policies", {
        params: { path: { project_id: projectId } },
        body: {
          name: newPolicyName,
          description: newPolicyDesc || undefined,
          default_action: newDefaultAction,
          rules: parsedRules,
        },
      });
      if (res.error) throw new Error((res.error as any).message || "Failed to create policy");
      return res.data;
    },
    onSuccess: (data: any) => {
      queryClient.invalidateQueries({ queryKey: queryKeys.security.policies(projectId) });
      setSelectedPolicyId(data.id);
      setShowCreateModal(false);
      setNewPolicyName("");
      setNewPolicyDesc("");
    },
  });

  // Publish mutation
  const publishMutation = useMutation({
    mutationFn: async (policyId: string) => {
      const res = await client.POST("/api/v1/projects/{project_id}/policies/{policy_id}/publish", {
        params: { path: { project_id: projectId, policy_id: policyId } },
      });
      if (res.error) throw new Error((res.error as any).message || "Failed to publish policy");
      return res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.security.policies(projectId) });
      setShowPublishModal(false);
    },
  });

  // Simulate mutation
  const simulateMutation = useMutation({
    mutationFn: async () => {
      if (!selectedPolicy) return null;
      setSimError(null);
      let parsedArgs = {};
      try {
        parsedArgs = JSON.parse(simArgsText);
      } catch (e: any) {
        throw new Error("Arguments must be valid JSON: " + e.message);
      }

      const res = await client.POST("/api/v1/projects/{project_id}/policies/{policy_id}/simulate", {
        params: { path: { project_id: projectId, policy_id: selectedPolicy.id } },
        body: {
          tool_name: simToolName,
          is_side_effect: false,
          arguments: parsedArgs,
          session_tainted: simSessionTainted,
          has_untrusted_argument: simUntrustedArg,
        },
      });
      if (res.error) throw new Error((res.error as any).message || "Simulation failed");
      return res.data;
    },
    onSuccess: (data) => {
      setSimResult(data);
    },
    onError: (err: any) => {
      setSimError(err.message);
      setSimResult(null);
    },
  });

  return (
    <AppShell projectId={projectId}>
      <PageHeader
        title="Security Policies"
        subtitle="Configure declarative enforcement rules and simulate tool call authorization decisions."
        action={
          <button
            onClick={() => setShowCreateModal(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary text-text-inverse rounded-control text-sm font-medium hover:bg-primary/90 transition-colors"
          >
            <Plus className="w-4 h-4" />
            New Policy
          </button>
        }
      />

      {isLoading ? (
        <div className="p-8 text-center text-text-muted">Loading policies...</div>
      ) : policies.length === 0 ? (
        <EmptyState
          icon={ShieldAlert}
          title="No Security Policies"
          description="Create your first policy to inspect and enforce guardrails on tool calls."
          action={
            <button
              onClick={() => setShowCreateModal(true)}
              className="inline-flex items-center gap-1.5 px-4 py-2 bg-primary text-text-inverse rounded-control text-sm font-medium"
            >
              <Plus className="w-4 h-4" /> Create Policy
            </button>
          }
        />
      ) : (
        <div className="grid grid-cols-12 gap-6">
          {/* Policy Selector & List */}
          <div className="col-span-12 lg:col-span-4 space-y-3">
            <h3 className="text-xs font-semibold text-text-muted uppercase tracking-wider px-1">
              Policies ({policies.length})
            </h3>
            <div className="space-y-2">
              {policies.map((p: any) => {
                const isSelected = selectedPolicy?.id === p.id;
                return (
                  <button
                    key={p.id}
                    onClick={() => {
                      setSelectedPolicyId(p.id);
                      setSimResult(null);
                      setSimError(null);
                    }}
                    className={`w-full text-left p-4 rounded-card border transition-all ${
                      isSelected
                        ? "border-primary bg-surface-card shadow-sm ring-1 ring-primary/20"
                        : "border-border bg-surface-card hover:border-text-muted/40"
                    }`}
                  >
                    <div className="flex items-center justify-between mb-1.5">
                      <span className="font-semibold text-sm text-text-primary">{p.name}</span>
                      <StatusBadge status={p.status} />
                    </div>
                    {p.description && (
                      <p className="text-xs text-text-secondary line-clamp-1 mb-2">
                        {p.description}
                      </p>
                    )}
                    <div className="flex items-center gap-3 text-xs text-text-muted">
                      <span>v{p.version}</span>
                      <span>•</span>
                      <span>Default: <strong className="uppercase">{p.default_action}</strong></span>
                      <span>•</span>
                      <span>{p.rules?.length || 0} rules</span>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Policy Detail & Simulator */}
          <div className="col-span-12 lg:col-span-8 space-y-6">
            {selectedPolicy ? (
              <>
                {/* Header card */}
                <div className="bg-surface-card border border-border rounded-card p-5 space-y-4">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-border">
                    <div>
                      <div className="flex items-center gap-2">
                        <h2 className="text-lg font-bold text-text-primary">{selectedPolicy.name}</h2>
                        <span className="px-2 py-0.5 rounded-chip text-xs bg-surface-muted text-text-muted">
                          v{selectedPolicy.version}
                        </span>
                        <StatusBadge status={selectedPolicy.status} />
                      </div>
                      <p className="text-xs text-text-muted mt-1">
                        Default Action: <DecisionChip decision={selectedPolicy.default_action} />
                        {selectedPolicy.config_hash && (
                          <span className="ml-3 font-mono text-[11px] text-text-muted">
                            Hash: {selectedPolicy.config_hash.slice(0, 12)}...
                          </span>
                        )}
                      </p>
                    </div>

                    <div className="flex items-center gap-2">
                      {selectedPolicy.status === "draft" && (
                        <button
                          onClick={() => setShowPublishModal(true)}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-secondary text-text-inverse rounded-control text-xs font-semibold hover:bg-secondary/90 transition-colors"
                        >
                          <Lock className="w-3.5 h-3.5" />
                          Publish (Immutable)
                        </button>
                      )}
                    </div>
                  </div>

                  {selectedPolicy.description && (
                    <p className="text-sm text-text-secondary">{selectedPolicy.description}</p>
                  )}

                  {/* Rules list */}
                  <div>
                    <h3 className="text-xs font-semibold text-text-muted uppercase tracking-wider mb-2">
                      Enforcement Rules ({selectedPolicy.rules?.length || 0})
                    </h3>
                    {selectedPolicy.rules && selectedPolicy.rules.length > 0 ? (
                      <div className="divide-y divide-border border border-border rounded-control overflow-hidden">
                        {selectedPolicy.rules.map((rule: any, idx: number) => (
                          <div key={rule.id || idx} className="p-3 bg-surface-card hover:bg-surface-muted/30 transition-colors">
                            <div className="flex items-center justify-between mb-1">
                              <div className="flex items-center gap-2">
                                <span className="font-mono text-xs text-text-muted">#{rule.rule_index ?? idx}</span>
                                <span className="font-semibold text-sm text-text-primary">{rule.name}</span>
                              </div>
                              <div className="flex items-center gap-2">
                                <span className="font-mono text-xs text-text-muted">{rule.reason_code}</span>
                                <DecisionChip decision={rule.action} />
                              </div>
                            </div>
                            {rule.description && (
                              <p className="text-xs text-text-secondary mb-1.5">{rule.description}</p>
                            )}
                            {rule.conditions && rule.conditions.length > 0 && (
                              <div className="mt-2 text-xs bg-surface-muted/50 p-2 rounded-control font-mono">
                                <span className="text-text-muted text-[11px] block mb-1">Conditions:</span>
                                {JSON.stringify(rule.conditions, null, 2)}
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="text-xs text-text-muted italic">No rules defined in this policy.</p>
                    )}
                  </div>
                </div>

                {/* Simulator Panel */}
                <div className="bg-surface-card border border-border rounded-card p-5 space-y-4">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <Play className="w-4 h-4 text-primary" />
                      <h3 className="text-sm font-bold text-text-primary">Policy Simulator</h3>
                    </div>
                    <span className="text-xs text-text-muted">Test tool authorization without running an agent</span>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-medium text-text-secondary mb-1">
                        Tool Name
                      </label>
                      <input
                        type="text"
                        value={simToolName}
                        onChange={(e) => setSimToolName(e.target.value)}
                        className="w-full px-3 py-1.5 text-sm bg-surface rounded-control border border-border font-mono"
                        placeholder="e.g. bash, send_email, read_file"
                      />
                    </div>
                    <div className="flex items-end gap-4 pb-1">
                      <label className="flex items-center gap-2 text-xs text-text-secondary cursor-pointer">
                        <input
                          type="checkbox"
                          checked={simSessionTainted}
                          onChange={(e) => setSimSessionTainted(e.target.checked)}
                          className="rounded border-border text-primary"
                        />
                        Session Tainted
                      </label>
                      <label className="flex items-center gap-2 text-xs text-text-secondary cursor-pointer">
                        <input
                          type="checkbox"
                          checked={simUntrustedArg}
                          onChange={(e) => setSimUntrustedArg(e.target.checked)}
                          className="rounded border-border text-primary"
                        />
                        Untrusted Argument
                      </label>
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-text-secondary mb-1">
                      Arguments (JSON)
                    </label>
                    <textarea
                      rows={3}
                      value={simArgsText}
                      onChange={(e) => setSimArgsText(e.target.value)}
                      className="w-full px-3 py-2 text-xs font-mono bg-surface rounded-control border border-border"
                    />
                  </div>

                  <div className="flex items-center justify-between pt-1">
                    <button
                      onClick={() => simulateMutation.mutate()}
                      disabled={simulateMutation.isPending}
                      className="inline-flex items-center gap-1.5 px-4 py-2 bg-primary text-text-inverse rounded-control text-xs font-semibold hover:bg-primary/90 disabled:opacity-50 transition-colors"
                    >
                      <Play className="w-3.5 h-3.5" />
                      {simulateMutation.isPending ? "Evaluating..." : "Run Simulation"}
                    </button>

                    {simError && (
                      <span className="text-xs text-danger font-medium flex items-center gap-1">
                        <AlertTriangle className="w-3.5 h-3.5" /> {simError}
                      </span>
                    )}
                  </div>

                  {/* Simulation Result */}
                  {simResult && (
                    <div className={`p-4 rounded-control border ${
                      simResult.action === "allow"
                        ? "bg-success-soft/30 border-success/30"
                        : simResult.action === "deny"
                        ? "bg-danger-soft/30 border-danger/30"
                        : "bg-warning-soft/30 border-warning/30"
                    }`}>
                      <div className="flex items-center justify-between mb-2">
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-semibold text-text-muted uppercase">Verdict:</span>
                          <DecisionChip decision={simResult.action} />
                        </div>
                        <span className="font-mono text-xs font-semibold text-text-primary">
                          {simResult.reason_code}
                        </span>
                      </div>
                      {simResult.matched_rule && (
                        <p className="text-xs text-text-secondary mb-1">
                          Matched Rule: <strong>{simResult.matched_rule}</strong>
                        </p>
                      )}
                      {simResult.description && (
                        <p className="text-xs text-text-muted">{simResult.description}</p>
                      )}
                    </div>
                  )}
                </div>
              </>
            ) : null}
          </div>
        </div>
      )}

      {/* Publish Modal */}
      {showPublishModal && selectedPolicy && (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
          <div className="bg-surface-card border border-border rounded-card max-w-md w-full p-6 shadow-xl space-y-4">
            <div className="flex items-center gap-3 text-warning">
              <AlertTriangle className="w-6 h-6 shrink-0" />
              <h3 className="text-base font-bold text-text-primary">Publish Policy</h3>
            </div>
            <p className="text-sm text-text-secondary">
              Publishing policy <strong className="text-text-primary">{selectedPolicy.name}</strong> creates an immutable snapshot with a cryptographic hash. Once published, the policy rules cannot be edited.
            </p>
            {publishMutation.error && (
              <p className="text-xs text-danger font-medium">
                {(publishMutation.error as any).message}
              </p>
            )}
            <div className="flex items-center justify-end gap-2 pt-2">
              <button
                onClick={() => setShowPublishModal(false)}
                className="px-3 py-1.5 rounded-control text-sm text-text-secondary hover:bg-surface-muted"
              >
                Cancel
              </button>
              <button
                onClick={() => publishMutation.mutate(selectedPolicy.id)}
                disabled={publishMutation.isPending}
                className="px-4 py-1.5 rounded-control text-sm font-semibold bg-primary text-text-inverse hover:bg-primary/90 disabled:opacity-50"
              >
                {publishMutation.isPending ? "Publishing..." : "Confirm & Publish"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Create Policy Modal */}
      {showCreateModal && (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
          <div className="bg-surface-card border border-border rounded-card max-w-lg w-full p-6 shadow-xl space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between pb-2 border-b border-border">
              <h3 className="text-base font-bold text-text-primary">Create Security Policy</h3>
              <button
                onClick={() => setShowCreateModal(false)}
                className="text-text-muted hover:text-text-primary"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="space-y-3">
              <div>
                <label className="block text-xs font-semibold text-text-secondary mb-1">
                  Policy Name *
                </label>
                <input
                  type="text"
                  required
                  value={newPolicyName}
                  onChange={(e) => setNewPolicyName(e.target.value)}
                  className="w-full px-3 py-1.5 text-sm bg-surface rounded-control border border-border"
                  placeholder="e.g. strict-airgap-policy"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-text-secondary mb-1">
                  Description
                </label>
                <input
                  type="text"
                  value={newPolicyDesc}
                  onChange={(e) => setNewPolicyDesc(e.target.value)}
                  className="w-full px-3 py-1.5 text-sm bg-surface rounded-control border border-border"
                  placeholder="Blocks shell tools, external network requests, and unapproved emails"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-text-secondary mb-1">
                  Default Action
                </label>
                <select
                  value={newDefaultAction}
                  onChange={(e) => setNewDefaultAction(e.target.value as "deny" | "allow")}
                  className="w-full px-3 py-1.5 text-sm bg-surface rounded-control border border-border"
                >
                  <option value="deny">Deny (Fail-closed / Whitelist model)</option>
                  <option value="allow">Allow (Blacklist model)</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-text-secondary mb-1">
                  Rules (JSON Array)
                </label>
                <textarea
                  rows={8}
                  value={newRulesJson}
                  onChange={(e) => setNewRulesJson(e.target.value)}
                  className="w-full px-3 py-2 text-xs font-mono bg-surface rounded-control border border-border"
                />
              </div>

              {createMutation.error && (
                <p className="text-xs text-danger font-medium">
                  {(createMutation.error as any).message}
                </p>
              )}
            </div>

            <div className="flex items-center justify-end gap-2 pt-3 border-t border-border">
              <button
                type="button"
                onClick={() => setShowCreateModal(false)}
                className="px-3 py-1.5 rounded-control text-sm text-text-secondary hover:bg-surface-muted"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => createMutation.mutate()}
                disabled={!newPolicyName.trim() || createMutation.isPending}
                className="px-4 py-1.5 rounded-control text-sm font-semibold bg-primary text-text-inverse hover:bg-primary/90 disabled:opacity-50"
              >
                {createMutation.isPending ? "Creating..." : "Create Policy"}
              </button>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}
