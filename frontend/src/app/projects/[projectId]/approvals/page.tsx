"use client";

import React, { useState } from "react";
import { useParams } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { client } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";
import { AppShell } from "@/components/layout/app-shell";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/ui/empty-state";
import { StatusBadge } from "@/components/ui/badge";
import { JsonViewer } from "@/components/ui/json-viewer";
import {
  ShieldCheck,
  Check,
  X,
  Clock,
  AlertTriangle,
  Lock,
} from "lucide-react";

export default function ApprovalsPage() {
  const params = useParams();
  const projectId = params.projectId as string;
  const queryClient = useQueryClient();

  const [activeTab, setActiveTab] = useState<"pending" | "history">("pending");
  const [decisionReason, setDecisionReason] = useState<Record<string, string>>({});

  // Current user & membership check
  const { data: me } = useQuery({
    queryKey: queryKeys.auth.me(),
    queryFn: async () => {
      const res = await client.GET("/api/v1/auth/me");
      return res.data;
    },
  });

  const { data: membersData } = useQuery({
    queryKey: queryKeys.projects.members(projectId),
    queryFn: async () => {
      const res = await client.GET("/api/v1/projects/{project_id}/members", {
        params: { path: { project_id: projectId } },
      });
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
  });

  const currentMember = membersData?.find((m: any) => m.user_id === me?.id);
  const canApprove = me?.is_admin || currentMember?.role === "owner" || currentMember?.role === "admin" || !!currentMember?.can_approve;

  // Approvals list
  const { data: approvalsData, isLoading } = useQuery({
    queryKey: queryKeys.approvals.all(projectId),
    queryFn: async () => {
      const res = await client.GET("/api/v1/projects/{project_id}/approvals", {
        params: { path: { project_id: projectId } },
      });
      if (res.error) throw new Error("Failed to load approvals");
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
    refetchInterval: 5000,
  });

  const allApprovals = approvalsData || [];
  const pendingApprovals = allApprovals.filter((a: any) => a.status === "pending");
  const historyApprovals = allApprovals.filter((a: any) => a.status !== "pending");

  const displayList = activeTab === "pending" ? pendingApprovals : historyApprovals;

  // Decide mutation
  const decideMutation = useMutation({
    mutationFn: async ({
      approvalId,
      decision,
      reason,
    }: {
      approvalId: string;
      decision: "approved" | "rejected";
      reason?: string;
    }) => {
      const res = await client.POST("/api/v1/projects/{project_id}/approvals/{approval_id}/decision", {
        params: { path: { project_id: projectId, approval_id: approvalId } },
        body: {
          decision,
          decision_reason: reason || undefined,
        },
      });
      if (res.error) throw new Error((res.error as any).message || "Failed to submit decision");
      return res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.approvals.all(projectId) });
      queryClient.invalidateQueries({ queryKey: queryKeys.security.summary(projectId) });
    },
  });

  return (
    <AppShell projectId={projectId}>
      <PageHeader
        title="Human-in-the-Loop Approvals"
        subtitle="Review, permit, or reject high-impact or ambiguous tool executions in real time."
      />

      {!canApprove && (
        <div className="bg-warning-soft/30 border border-warning/30 rounded-card p-3 mb-6 flex items-center gap-2.5 text-xs text-warning">
          <Lock className="w-4 h-4 shrink-0" />
          <span>
            You have read-only access to approvals. Only project admins, owners, or members with the <code>can_approve</code> permission can authorize actions.
          </span>
        </div>
      )}

      {/* Tabs */}
      <div className="flex items-center gap-4 border-b border-border mb-6">
        <button
          onClick={() => setActiveTab("pending")}
          className={`pb-3 text-sm font-semibold transition-colors flex items-center gap-2 relative ${
            activeTab === "pending"
              ? "text-primary border-b-2 border-primary"
              : "text-text-muted hover:text-text-primary"
          }`}
        >
          Pending
          <span
            className={`px-1.5 py-0.5 rounded-chip text-xs font-bold ${
              pendingApprovals.length > 0
                ? "bg-warning-soft text-warning"
                : "bg-surface-muted text-text-muted"
            }`}
          >
            {pendingApprovals.length}
          </span>
        </button>

        <button
          onClick={() => setActiveTab("history")}
          className={`pb-3 text-sm font-semibold transition-colors flex items-center gap-2 relative ${
            activeTab === "history"
              ? "text-primary border-b-2 border-primary"
              : "text-text-muted hover:text-text-primary"
          }`}
        >
          History ({historyApprovals.length})
        </button>
      </div>

      {isLoading ? (
        <div className="p-8 text-center text-text-muted">Loading approvals...</div>
      ) : displayList.length === 0 ? (
        <EmptyState
          icon={ShieldCheck}
          title={activeTab === "pending" ? "No Approvals Pending" : "No Past Approvals"}
          description={
            activeTab === "pending"
              ? "All tool executions are either permitted by policy or already resolved."
              : "Historical approval decisions will appear here."
          }
        />
      ) : (
        <div className="space-y-4">
          {displayList.map((app: any) => {
            const reason = decisionReason[app.id] || "";
            const isPending = app.status === "pending";

            return (
              <div
                key={app.id}
                className="bg-surface-card border border-border rounded-card p-5 space-y-4 hover:border-text-muted/40 transition-colors"
              >
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-border">
                  <div className="flex items-center gap-3">
                    <span className="font-mono text-base font-bold text-text-primary">
                      {app.tool_name}
                    </span>
                    <StatusBadge status={app.status} />
                  </div>

                  <div className="flex items-center gap-3 text-xs text-text-muted font-mono">
                    <span>Created: {new Date(app.created_at).toLocaleTimeString()}</span>
                    <span>•</span>
                    <span className="flex items-center gap-1">
                      <Clock className="w-3.5 h-3.5" />
                      Expires: {new Date(app.expires_at).toLocaleTimeString()}
                    </span>
                  </div>
                </div>

                {/* Arguments Preview */}
                <div>
                  <h4 className="text-xs font-semibold text-text-muted uppercase tracking-wider mb-2">
                    Proposed Tool Arguments
                  </h4>
                  <div className="bg-surface-muted/50 border border-border rounded-control p-3">
                    <JsonViewer data={app.arguments} defaultExpanded={true} />
                  </div>
                </div>

                {/* Additional details */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs text-text-muted">
                  <div>
                    <span>Session: </span>
                    <span className="font-mono text-text-primary">{app.session_id?.slice(0, 8)}...</span>
                  </div>
                  <div>
                    <span>Args Hash: </span>
                    <span className="font-mono text-text-primary">{app.arguments_hash?.slice(0, 10)}...</span>
                  </div>
                  {app.decision_reason && (
                    <div className="col-span-2">
                      <span>Reason: </span>
                      <span className="text-text-primary italic">{app.decision_reason}</span>
                    </div>
                  )}
                </div>

                {/* Pending action buttons */}
                {isPending && (
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-3 border-t border-border">
                    <input
                      type="text"
                      placeholder="Optional decision reason or note..."
                      value={reason}
                      onChange={(e) =>
                        setDecisionReason({ ...decisionReason, [app.id]: e.target.value })
                      }
                      className="px-3 py-1.5 text-xs bg-surface border border-border rounded-control flex-1 max-w-md"
                    />

                    <div className="flex items-center gap-2">
                      <button
                        onClick={() =>
                          decideMutation.mutate({
                            approvalId: app.id,
                            decision: "rejected",
                            reason,
                          })
                        }
                        disabled={!canApprove || decideMutation.isPending}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-danger-soft text-danger hover:bg-danger/20 rounded-control text-xs font-semibold disabled:opacity-40 transition-colors"
                      >
                        <X className="w-3.5 h-3.5" />
                        Reject Tool Call
                      </button>

                      <button
                        onClick={() =>
                          decideMutation.mutate({
                            approvalId: app.id,
                            decision: "approved",
                            reason,
                          })
                        }
                        disabled={!canApprove || decideMutation.isPending}
                        className="inline-flex items-center gap-1.5 px-4 py-1.5 bg-success text-text-inverse hover:bg-success/90 rounded-control text-xs font-semibold disabled:opacity-40 transition-colors"
                      >
                        <Check className="w-3.5 h-3.5" />
                        Authorize Execution
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </AppShell>
  );
}
