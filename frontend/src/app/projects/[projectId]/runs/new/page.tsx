"use client";

import React, { use, useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useMutation } from "@tanstack/react-query";
import { Check, ChevronRight, AlertTriangle, PlaySquare } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { PageHeader } from "@/components/ui/page-header";
import { StatusBadge } from "@/components/ui/badge";
import { apiClient } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";

export default function NewRunWizardPage({ params }: { params: Promise<{ projectId: string }> }) {
  const resolvedParams = use(params);
  const projectId = resolvedParams.projectId;
  const router = useRouter();

  const [step, setStep] = useState(1);
  const [error, setError] = useState<string | null>(null);

  // Step 1: Agent & Version
  const [selectedAgentId, setSelectedAgentId] = useState<string>("");
  const [selectedVersionId, setSelectedVersionId] = useState<string>("");

  // Step 2: Dataset
  const [selectedDatasetId, setSelectedDatasetId] = useState<string>("");

  // Step 3: Policy & Enforcement
  const [selectedPolicyId, setSelectedPolicyId] = useState<string>("");
  const [enforcementMode, setEnforcementMode] = useState<string>("enforce");
  const [approvalMode, setApprovalMode] = useState<string>("auto_approve_scripted");

  // Step 4: Execution Parameters
  const [trials, setTrials] = useState<number>(1);
  const [kValues, setKValues] = useState<string>("1");
  const [seed, setSeed] = useState<number>(42);
  const [concurrency, setConcurrency] = useState<number>(4);
  const [costBudget, setCostBudget] = useState<string>("");

  // Queries
  const { data: agents = [] } = useQuery({
    queryKey: queryKeys.agents.all(projectId),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/agents", {
        params: { path: { project_id: projectId } },
      });
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
  });

  const { data: versions = [] } = useQuery({
    queryKey: selectedAgentId ? queryKeys.agents.versions(projectId, selectedAgentId) : ["none"],
    queryFn: async () => {
      if (!selectedAgentId) return [];
      const res = await apiClient.GET("/api/v1/projects/{project_id}/agents/{agent_id}/versions", {
        params: { path: { project_id: projectId, agent_id: selectedAgentId } },
      });
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
    enabled: !!selectedAgentId,
  });

  const { data: datasets = [] } = useQuery({
    queryKey: queryKeys.datasets.all(projectId),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/datasets", {
        params: { path: { project_id: projectId } },
      });
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
  });

  const { data: policies = [] } = useQuery({
    queryKey: queryKeys.security.policies(projectId),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/policies", {
        params: { path: { project_id: projectId } },
      });
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
  });

  // Selected entities for review
  const curAgent = agents.find((a: any) => a.id === selectedAgentId);
  const curDataset = datasets.find((d: any) => d.id === selectedDatasetId);
  const curPolicy = policies.find((p: any) => p.id === selectedPolicyId);

  // Submit Mutation
  const createRunMutation = useMutation({
    mutationFn: async () => {
      setError(null);
      const parsedK = kValues.split(",").map((x) => parseInt(x.trim())).filter((n) => !isNaN(n));
      for (const k of parsedK) {
        if (k > trials) {
          throw new Error(`k value (${k}) cannot exceed number of trials (${trials})`);
        }
      }

      const res = await apiClient.POST("/api/v1/projects/{project_id}/runs", {
        params: { path: { project_id: projectId } },
        body: {
          agent_id: selectedAgentId,
          agent_version_id: selectedVersionId || undefined,
          dataset_id: selectedDatasetId,
          policy_id: selectedPolicyId || undefined,
          enforcement_mode: enforcementMode,
          approval_mode: approvalMode,
          trials_per_task: trials,
          k_values: parsedK.length > 0 ? parsedK : [1],
          run_seed: seed,
          concurrency: concurrency,
          cost_budget_usd: costBudget ? parseFloat(costBudget) : undefined,
        },
      });

      if (res.error) {
        throw new Error((res.error as any).detail || "Failed to launch evaluation run");
      }
      return res.data;
    },
    onSuccess: (data) => {
      if (data?.id) {
        router.push(`/projects/${projectId}/runs/${data.id}`);
      }
    },
    onError: (err: any) => setError(err.message),
  });

  const steps = [
    { num: 1, title: "Agent" },
    { num: 2, title: "Dataset" },
    { num: 3, title: "Policy" },
    { num: 4, title: "Parameters" },
    { num: 5, title: "Review" },
  ];

  return (
    <AppShell projectId={projectId}>
      <PageHeader
        title="Launch Evaluation Run"
        description="Configure an evaluation run with deterministic seeds, policy enforcement, and reliability estimators."
      />

      {/* Stepper Header */}
      <div className="flex items-center justify-between mb-8 max-w-2xl bg-surface p-3 border border-border rounded-card">
        {steps.map((s, idx) => {
          const isDone = s.num < step;
          const isCur = s.num === step;
          return (
            <React.Fragment key={s.num}>
              <div className="flex items-center gap-2">
                <div
                  className={`w-6 h-6 rounded-full flex items-center justify-center text-xs font-semibold ${
                    isDone
                      ? "bg-success text-white"
                      : isCur
                      ? "bg-primary text-white"
                      : "bg-surface-muted text-text-muted"
                  }`}
                >
                  {isDone ? <Check className="w-3.5 h-3.5" /> : s.num}
                </div>
                <span className={`text-xs font-medium ${isCur ? "text-text font-bold" : "text-text-muted"}`}>
                  {s.title}
                </span>
              </div>
              {idx < steps.length - 1 && <div className="h-px bg-border flex-1 mx-2" />}
            </React.Fragment>
          );
        })}
      </div>

      {error && (
        <div className="mb-6 p-4 bg-danger-soft border border-danger/20 text-danger text-xs rounded-card max-w-2xl flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 flex-shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Step Content */}
      <div className="bg-surface border border-border rounded-card p-6 max-w-2xl shadow-sm">
        {/* Step 1: Agent & Version */}
        {step === 1 && (
          <div className="space-y-4">
            <h3 className="text-sm font-semibold text-text">Select Target Agent & Version</h3>
            <div>
              <label className="block text-xs font-medium text-text mb-1">Target Agent</label>
              <select
                value={selectedAgentId}
                onChange={(e) => {
                  setSelectedAgentId(e.target.value);
                  setSelectedVersionId("");
                }}
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs"
              >
                <option value="">-- Choose Agent --</option>
                {agents.map((ag: any) => (
                  <option key={ag.id} value={ag.id}>
                    {ag.name} ({ag.adapter_type})
                  </option>
                ))}
              </select>
            </div>

            {selectedAgentId && (
              <div>
                <label className="block text-xs font-medium text-text mb-1">Agent Version</label>
                <select
                  value={selectedVersionId}
                  onChange={(e) => setSelectedVersionId(e.target.value)}
                  className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs"
                >
                  <option value="">Latest Published Version</option>
                  {versions.map((ver: any) => (
                    <option key={ver.id} value={ver.id}>
                      v{ver.version_number} ({ver.config_hash?.slice(0, 8)}...)
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>
        )}

        {/* Step 2: Dataset */}
        {step === 2 && (
          <div className="space-y-4">
            <h3 className="text-sm font-semibold text-text">Select Evaluation Dataset</h3>
            <div>
              <label className="block text-xs font-medium text-text mb-1">Benchmark Suite</label>
              <select
                value={selectedDatasetId}
                onChange={(e) => setSelectedDatasetId(e.target.value)}
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs"
              >
                <option value="">-- Choose Dataset --</option>
                {datasets.map((ds: any) => (
                  <option key={ds.id} value={ds.id}>
                    {ds.name} ({ds.task_count || 0} tasks)
                  </option>
                ))}
              </select>
            </div>

            {curDataset && (
              <div className="p-3 bg-surface-muted border border-border rounded text-xs space-y-1">
                <div className="font-semibold text-text">{curDataset.name}</div>
                <div className="text-text-muted">{curDataset.description}</div>
                <div className="text-[11px] font-mono text-text-muted pt-1">
                  SHA-256: {curDataset.content_hash}
                </div>
              </div>
            )}
          </div>
        )}

        {/* Step 3: Policy & Enforcement */}
        {step === 3 && (
          <div className="space-y-4">
            <h3 className="text-sm font-semibold text-text">Security Policy & Enforcement Mode</h3>
            <div>
              <label className="block text-xs font-medium text-text mb-1">Security Policy</label>
              <select
                value={selectedPolicyId}
                onChange={(e) => setSelectedPolicyId(e.target.value)}
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs"
              >
                <option value="">-- No Policy (Open Gateway) --</option>
                {policies.map((pol: any) => (
                  <option key={pol.id} value={pol.id}>
                    {pol.name} ({pol.status})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-medium text-text mb-1">Enforcement Mode</label>
              <select
                value={enforcementMode}
                onChange={(e) => setEnforcementMode(e.target.value)}
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs"
              >
                <option value="enforce">enforce (Active runtime blocking & approvals)</option>
                <option value="observe">observe (Audit and record violations without blocking)</option>
                <option value="audit">audit (Log all events with strict tamper-evident trail)</option>
                <option value="strict">strict (Fail-closed on any ambiguity)</option>
                <option value="none">none (Unprotected baseline comparison)</option>
              </select>
            </div>

            <div>
              <label className="block text-xs font-medium text-text mb-1">Side-Effect Approval Mode</label>
              <select
                value={approvalMode}
                onChange={(e) => setApprovalMode(e.target.value)}
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs"
              >
                <option value="auto_approve_scripted">
                  auto_approve_scripted (Auto-approve required side-effects)
                </option>
                <option value="interactive">
                  interactive (Pause and wait for human approver decision)
                </option>
              </select>
              {approvalMode === "auto_approve_scripted" && (
                <p className="mt-1.5 text-[11px] text-warning flex items-center gap-1">
                  <AlertTriangle className="w-3.5 h-3.5" />
                  <span>
                    Auto-approve simulates an approver granting authorization. A visible warning is attached to metrics.
                  </span>
                </p>
              )}
            </div>
          </div>
        )}

        {/* Step 4: Execution Parameters */}
        {step === 4 && (
          <div className="space-y-4">
            <h3 className="text-sm font-semibold text-text">Execution & Statistical Parameters</h3>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-text mb-1">Trials Per Task (n)</label>
                <input
                  type="number"
                  min={1}
                  max={20}
                  value={trials}
                  onChange={(e) => setTrials(parseInt(e.target.value) || 1)}
                  className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-text mb-1">k Values (comma-separated)</label>
                <input
                  type="text"
                  value={kValues}
                  onChange={(e) => setKValues(e.target.value)}
                  placeholder="1, 2, 3"
                  className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs font-mono"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-text mb-1">Master Run Seed</label>
                <input
                  type="number"
                  value={seed}
                  onChange={(e) => setSeed(parseInt(e.target.value) || 42)}
                  className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs font-mono"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-text mb-1">Worker Concurrency</label>
                <input
                  type="number"
                  min={1}
                  max={16}
                  value={concurrency}
                  onChange={(e) => setConcurrency(parseInt(e.target.value) || 4)}
                  className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-text mb-1">Cost Budget (USD, optional)</label>
              <input
                type="number"
                step="0.01"
                value={costBudget}
                onChange={(e) => setCostBudget(e.target.value)}
                placeholder="5.00"
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs"
              />
            </div>
          </div>
        )}

        {/* Step 5: Review & Launch */}
        {step === 5 && (
          <div className="space-y-4">
            <h3 className="text-sm font-semibold text-text">Review Configuration Snapshot</h3>
            <div className="bg-surface-muted border border-border rounded-card p-4 space-y-2 text-xs">
              <div className="flex justify-between py-1 border-b border-border">
                <span className="text-text-muted">Target Agent:</span>
                <span className="font-semibold text-text">{curAgent?.name || "—"}</span>
              </div>
              <div className="flex justify-between py-1 border-b border-border">
                <span className="text-text-muted">Dataset:</span>
                <span className="font-semibold text-text">{curDataset?.name || "—"}</span>
              </div>
              <div className="flex justify-between py-1 border-b border-border">
                <span className="text-text-muted">Policy & Mode:</span>
                <span className="font-semibold text-text">
                  {curPolicy?.name || "None"} ({enforcementMode})
                </span>
              </div>
              <div className="flex justify-between py-1 border-b border-border">
                <span className="text-text-muted">Trials & k values:</span>
                <span className="font-mono text-text">
                  {trials} trials (k={kValues})
                </span>
              </div>
              <div className="flex justify-between py-1">
                <span className="text-text-muted">Seed & Concurrency:</span>
                <span className="font-mono text-text">
                  seed={seed}, workers={concurrency}
                </span>
              </div>
            </div>
          </div>
        )}

        {/* Stepper Navigation Buttons */}
        <div className="flex justify-between mt-8 pt-4 border-t border-border">
          {step > 1 ? (
            <button
              type="button"
              onClick={() => setStep(step - 1)}
              className="px-3 py-1.5 bg-surface border border-border rounded-btn text-xs text-text-muted hover:text-text"
            >
              Back
            </button>
          ) : (
            <div />
          )}

          {step < 5 ? (
            <button
              type="button"
              disabled={
                (step === 1 && !selectedAgentId) ||
                (step === 2 && !selectedDatasetId)
              }
              onClick={() => setStep(step + 1)}
              className="px-4 py-1.5 bg-primary text-white rounded-btn text-xs font-medium hover:bg-primary-hover disabled:opacity-50"
            >
              Continue
            </button>
          ) : (
            <button
              type="button"
              disabled={createRunMutation.isPending}
              onClick={() => createRunMutation.mutate()}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 bg-primary text-white rounded-btn text-xs font-medium hover:bg-primary-hover disabled:opacity-50"
            >
              <PlaySquare className="w-4 h-4" />
              <span>{createRunMutation.isPending ? "Starting Queue..." : "Start Evaluation"}</span>
            </button>
          )}
        </div>
      </div>
    </AppShell>
  );
}
