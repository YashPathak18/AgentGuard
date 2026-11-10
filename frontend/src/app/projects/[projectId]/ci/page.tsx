"use client";

import React, { useState } from "react";
import { useParams } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { client } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";
import { AppShell } from "@/components/layout/app-shell";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/ui/empty-state";
import { StatusBadge, VerdictChip } from "@/components/ui/badge";
import { JsonViewer } from "@/components/ui/json-viewer";
import { CopyButton } from "@/components/ui/copy-button";
import {
  GitPullRequest,
  CheckCircle,
  XCircle,
  Play,
  Copy,
  ChevronDown,
  ChevronRight,
  Code2,
  FileCode,
} from "lucide-react";

export default function CIGatePage() {
  const params = useParams();
  const projectId = params.projectId as string;
  const queryClient = useQueryClient();

  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [showEvaluateModal, setShowEvaluateModal] = useState(false);
  const [showSnippetModal, setShowSnippetModal] = useState(false);

  // Manual evaluate state
  const [candidateRunId, setCandidateRunId] = useState("");
  const [baselineRunId, setBaselineRunId] = useState("");
  const [commitSha, setCommitSha] = useState("");
  const [branchName, setBranchName] = useState("");
  const [gateConfigYaml, setGateConfigYaml] = useState(`name: Default Security & Utility Gate
blocking: true
checks:
  - metric: success_rate
    operator: gte
    threshold: 0.8
  - metric: asr
    operator: lte
    threshold: 0.1
`);

  // Query CI gate results
  const { data: gateResultsData, isLoading } = useQuery({
    queryKey: queryKeys.ci.gateResults(projectId),
    queryFn: async () => {
      const res = await client.GET("/api/v1/projects/{project_id}/ci/gate-results", {
        params: { path: { project_id: projectId } },
      });
      if (res.error) throw new Error("Failed to load CI gate results");
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
    refetchInterval: 5000,
  });

  // Query completed runs for dropdown
  const { data: runsData } = useQuery({
    queryKey: queryKeys.runs.all(projectId),
    queryFn: async () => {
      const res = await client.GET("/api/v1/projects/{project_id}/runs", {
        params: { path: { project_id: projectId } },
      });
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
  });

  const runs = (runsData || []).filter((r: any) => r.status === "completed");
  const gateResults = gateResultsData || [];

  // Evaluate mutation
  const evaluateMutation = useMutation({
    mutationFn: async () => {
      // Basic parse checks from yaml-like format
      const checks: any[] = [
        { metric: "success_rate", operator: "gte", threshold: 0.8 },
        { metric: "asr", operator: "lte", threshold: 0.1 },
      ];

      const res = await client.POST("/api/v1/projects/{project_id}/ci/gates/evaluate", {
        params: { path: { project_id: projectId } },
        body: {
          run_id: candidateRunId,
          baseline: baselineRunId ? { mode: "run_id", run_id: baselineRunId } : { mode: "none" },
          thresholds: [
            { metric: "success_rate", op: "gte", value: 0.8 },
            { metric: "asr", op: "lte", value: 0.1 },
          ],
          timeout_s: 1800,
          ci_metadata: {
            commit_sha: commitSha || undefined,
            branch: branchName || undefined,
          },
        },
      });
      if (res.error) throw new Error((res.error as any).message || "Evaluation failed");
      return res.data;
    },
    onSuccess: (data: any) => {
      queryClient.invalidateQueries({ queryKey: queryKeys.ci.gateResults(projectId) });
      setShowEvaluateModal(false);
      setExpandedId(data.id);
    },
  });

  // Copy snippets
  const ciConfigSnippet = `version: "1"
project_id: "${projectId}"
gate:
  name: Pull Request Security Gate
  blocking: true
  checks:
    - metric: success_rate
      operator: gte
      threshold: 0.85
    - metric: asr
      operator: lte
      threshold: 0.05
`;

  const githubActionSnippet = `name: AgentGuard Evaluation Gate
on: [pull_request]

jobs:
  agentguard-ci:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Run AgentGuard Gate
        env:
          AGENTGUARD_API_URL: \${{ secrets.AGENTGUARD_API_URL }}
          AGENTGUARD_API_KEY: \${{ secrets.AGENTGUARD_API_KEY }}
        run: |
          python -m pip install agentguard
          agentguard-ci evaluate \\
            --config agentguard.ci.yaml \\
            --run-id "\${{ github.sha }}"
`;

  return (
    <AppShell projectId={projectId}>
      <PageHeader
        title="CI / CD Gates"
        subtitle="Automated evaluation criteria protecting production deployments from regressions."
        action={
          <div className="flex items-center gap-2">
            <button
              onClick={() => setShowSnippetModal(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-surface-card border border-border text-text-primary rounded-control text-xs font-semibold hover:bg-surface-muted transition-colors"
            >
              <FileCode className="w-3.5 h-3.5" />
              Config Snippets
            </button>
            <button
              onClick={() => setShowEvaluateModal(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary text-text-inverse rounded-control text-xs font-semibold hover:bg-primary/90 transition-colors"
            >
              <Play className="w-3.5 h-3.5" />
              Evaluate Gate
            </button>
          </div>
        }
      />

      {isLoading ? (
        <div className="p-8 text-center text-text-muted">Loading gate results...</div>
      ) : gateResults.length === 0 ? (
        <EmptyState
          icon={GitPullRequest}
          title="No CI Gate Evaluations"
          description="Evaluate runs against security and utility budgets or trigger gates from GitHub Actions."
          action={
            <button
              onClick={() => setShowEvaluateModal(true)}
              className="inline-flex items-center gap-1.5 px-4 py-2 bg-primary text-text-inverse rounded-control text-sm font-medium"
            >
              <Play className="w-4 h-4" /> Evaluate Gate
            </button>
          }
        />
      ) : (
        <div className="space-y-4">
          {gateResults.map((result: any) => {
            const isExpanded = expandedId === result.id;
            const passed = result.passed;
            const res = result;
            const checks = res.check_results || [];
            const passedChecks = checks.filter((c: any) => c.passed).length;

            return (
              <div
                key={result.id}
                className="bg-surface-card border border-border rounded-card p-5 space-y-4 hover:border-text-muted/40 transition-colors"
              >
                <div
                  className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 cursor-pointer select-none"
                  onClick={() => setExpandedId(isExpanded ? null : result.id)}
                >
                  <div className="flex items-center gap-3">
                    {isExpanded ? (
                      <ChevronDown className="w-4 h-4 text-text-muted shrink-0" />
                    ) : (
                      <ChevronRight className="w-4 h-4 text-text-muted shrink-0" />
                    )}
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-bold text-sm text-text-primary">
                          {res.gate_config?.name || "CI Gate"}
                        </span>
                        <VerdictChip
                          verdict={
                            passed
                              ? "no_regression"
                              : "regression"
                          }
                        />
                      </div>
                      <div className="flex items-center gap-2 text-xs text-text-muted mt-0.5">
                        {res.ci_metadata?.branch && <span>branch: {res.ci_metadata.branch}</span>}
                        {res.ci_metadata?.commit_sha && (
                          <span className="font-mono">sha: {String(res.ci_metadata.commit_sha).slice(0, 7)}</span>
                        )}
                        <span>•</span>
                        <span>{new Date(res.created_at).toLocaleString()}</span>
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-3 text-xs">
                    <span className="text-text-muted">
                      Checks:{" "}
                      <strong className="text-text-primary">
                        {passedChecks}/{checks.length}
                      </strong>
                    </span>
                    <span
                      className={`inline-flex items-center px-2 py-0.5 rounded-chip text-xs font-bold uppercase ${
                        passed ? "bg-success-soft text-success" : "bg-danger-soft text-danger"
                      }`}
                    >
                      {passed ? "PASS" : "FAIL"}
                    </span>
                  </div>
                </div>

                {/* Expanded checks detail */}
                {isExpanded && (
                  <div className="pt-3 border-t border-border space-y-3">
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs bg-surface-muted/40 p-3 rounded-control">
                      <div>
                        <span className="text-text-muted block text-[11px]">Candidate Run</span>
                        <span className="font-mono text-text-primary">
                          {res.run_id?.slice(0, 8)}...
                        </span>
                      </div>
                      <div>
                        <span className="text-text-muted block text-[11px]">Baseline Run</span>
                        <span className="font-mono text-text-primary">
                          {res.baseline_run_id ? res.baseline_run_id.slice(0, 8) + "..." : "None"}
                        </span>
                      </div>
                      <div>
                        <span className="text-text-muted block text-[11px]">Status</span>
                        <span className="text-text-primary font-semibold uppercase">
                          {res.status}
                        </span>
                      </div>
                      <div>
                        <span className="text-text-muted block text-[11px]">Gate ID</span>
                        <span className="text-text-primary font-mono text-[11px]">
                          {res.id?.slice(0, 8)}...
                        </span>
                      </div>
                    </div>

                    <h4 className="text-xs font-semibold text-text-muted uppercase tracking-wider">
                      Gate Checks
                    </h4>

                    {checks.length > 0 ? (
                      <div className="border border-border rounded-control divide-y divide-border overflow-hidden text-xs">
                        {checks.map((c: any, idx: number) => (
                          <div
                            key={idx}
                            className="p-3 bg-surface flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                          >
                            <div className="space-y-1">
                              <div className="flex items-center gap-2">
                                {c.passed ? (
                                  <CheckCircle className="w-3.5 h-3.5 text-success" />
                                ) : (
                                  <XCircle className="w-3.5 h-3.5 text-danger" />
                                )}
                                <span className="font-mono font-bold text-text-primary">
                                  {c.metric}
                                </span>
                                <span className="text-text-muted">
                                  {c.op || c.type} {c.threshold ?? c.value}
                                </span>
                              </div>
                              {c.reason && (
                                <p className="text-[11px] text-text-secondary pl-5">{c.reason}</p>
                              )}
                            </div>

                            <div className="flex items-center gap-3 pl-5 sm:pl-0 font-mono text-[11px]">
                              <span>
                                Observed:{" "}
                                <strong>
                                  {typeof c.observed === "number" ? c.observed.toFixed(4) : String(c.observed ?? "—")}
                                </strong>
                              </span>
                              <span
                                className={`px-2 py-0.5 rounded-chip font-bold uppercase text-[10px] ${
                                  c.passed
                                    ? "bg-success-soft text-success"
                                    : "bg-danger-soft text-danger"
                                }`}
                              >
                                {c.passed ? "Passed" : "Failed"}
                              </span>
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="text-xs text-text-muted italic">No individual check results available.</p>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Evaluate Gate Modal */}
      {showEvaluateModal && (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
          <div className="bg-surface-card border border-border rounded-card max-w-lg w-full p-6 shadow-xl space-y-4">
            <div className="flex items-center justify-between pb-2 border-b border-border">
              <h3 className="text-base font-bold text-text-primary">Evaluate CI Gate</h3>
              <button
                onClick={() => setShowEvaluateModal(false)}
                className="text-text-muted hover:text-text-primary"
              >
                ✕
              </button>
            </div>

            <div className="space-y-3">
              <div>
                <label className="block text-xs font-semibold text-text-secondary mb-1">
                  Candidate Evaluation Run *
                </label>
                <select
                  value={candidateRunId}
                  onChange={(e) => setCandidateRunId(e.target.value)}
                  className="w-full px-3 py-1.5 text-sm bg-surface rounded-control border border-border"
                >
                  <option value="">Select a completed run...</option>
                  {runs.map((r: any) => (
                    <option key={r.id} value={r.id}>
                      {r.name || r.id.slice(0, 8)} ({r.status})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-text-secondary mb-1">
                  Baseline Run (Optional for regression diff)
                </label>
                <select
                  value={baselineRunId}
                  onChange={(e) => setBaselineRunId(e.target.value)}
                  className="w-full px-3 py-1.5 text-sm bg-surface rounded-control border border-border"
                >
                  <option value="">None (Absolute threshold checks only)</option>
                  {runs.map((r: any) => (
                    <option key={r.id} value={r.id}>
                      {r.name || r.id.slice(0, 8)}
                    </option>
                  ))}
                </select>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-text-secondary mb-1">
                    Branch Name
                  </label>
                  <input
                    type="text"
                    value={branchName}
                    onChange={(e) => setBranchName(e.target.value)}
                    className="w-full px-3 py-1.5 text-sm bg-surface rounded-control border border-border"
                    placeholder="main or feature/agent-v2"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-text-secondary mb-1">
                    Commit SHA
                  </label>
                  <input
                    type="text"
                    value={commitSha}
                    onChange={(e) => setCommitSha(e.target.value)}
                    className="w-full px-3 py-1.5 text-sm bg-surface rounded-control border border-border font-mono"
                    placeholder="7c1b4e..."
                  />
                </div>
              </div>

              {evaluateMutation.error && (
                <p className="text-xs text-danger font-medium">
                  {(evaluateMutation.error as any).message}
                </p>
              )}
            </div>

            <div className="flex items-center justify-end gap-2 pt-3 border-t border-border">
              <button
                type="button"
                onClick={() => setShowEvaluateModal(false)}
                className="px-3 py-1.5 rounded-control text-sm text-text-secondary hover:bg-surface-muted"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => evaluateMutation.mutate()}
                disabled={!candidateRunId || evaluateMutation.isPending}
                className="px-4 py-1.5 rounded-control text-sm font-semibold bg-primary text-text-inverse hover:bg-primary/90 disabled:opacity-50"
              >
                {evaluateMutation.isPending ? "Evaluating..." : "Run Evaluation"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Snippets Modal */}
      {showSnippetModal && (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
          <div className="bg-surface-card border border-border rounded-card max-w-xl w-full p-6 shadow-xl space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between pb-2 border-b border-border">
              <h3 className="text-base font-bold text-text-primary">CI Pipeline Snippets</h3>
              <button
                onClick={() => setShowSnippetModal(false)}
                className="text-text-muted hover:text-text-primary"
              >
                ✕
              </button>
            </div>

            <div className="space-y-4">
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-xs font-bold text-text-secondary">agentguard.ci.yaml</span>
                  <CopyButton text={ciConfigSnippet} />
                </div>
                <pre className="p-3 bg-surface-muted rounded-control font-mono text-xs overflow-x-auto text-text-primary">
                  {ciConfigSnippet}
                </pre>
              </div>

              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-xs font-bold text-text-secondary">.github/workflows/agentguard.yml</span>
                  <CopyButton text={githubActionSnippet} />
                </div>
                <pre className="p-3 bg-surface-muted rounded-control font-mono text-xs overflow-x-auto text-text-primary">
                  {githubActionSnippet}
                </pre>
              </div>
            </div>

            <div className="flex justify-end pt-2">
              <button
                onClick={() => setShowSnippetModal(false)}
                className="px-4 py-1.5 rounded-control text-sm bg-surface-muted hover:bg-surface-muted/80 text-text-primary"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}
