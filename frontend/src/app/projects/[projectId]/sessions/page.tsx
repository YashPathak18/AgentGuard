"use client";

import React, { useState } from "react";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { client } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";
import { AppShell } from "@/components/layout/app-shell";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/ui/empty-state";
import { StatusBadge, DecisionChip } from "@/components/ui/badge";
import { JsonViewer } from "@/components/ui/json-viewer";
import { CopyButton } from "@/components/ui/copy-button";
import {
  Layers,
  ShieldAlert,
  AlertTriangle,
  Clock,
  CheckCircle,
  Activity,
  Terminal,
} from "lucide-react";

export default function SessionsPage() {
  const params = useParams();
  const projectId = params.projectId as string;
  const [selectedSessionId, setSelectedSessionId] = useState<string | null>(null);

  // List sessions
  const { data: sessionsData, isLoading } = useQuery({
    queryKey: queryKeys.security.sessions(projectId),
    queryFn: async () => {
      const res = await client.GET("/api/v1/projects/{project_id}/security/sessions", {
        params: { path: { project_id: projectId } },
      });
      if (res.error) throw new Error("Failed to load sessions");
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
    refetchInterval: 5000,
  });

  const sessions = sessionsData || [];
  const selectedSession = sessions.find((s: any) => s.id === selectedSessionId) || null;

  // Calls for selected session
  const { data: callsData, isLoading: callsLoading } = useQuery({
    queryKey: ["projects", projectId, "sessions", selectedSessionId, "calls"],
    queryFn: async () => {
      if (!selectedSessionId) return [];
      const res = await client.GET("/api/v1/projects/{project_id}/gateway/sessions/{session_id}/calls", {
        params: { path: { project_id: projectId, session_id: selectedSessionId } },
      });
      if (res.error) return [];
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
    enabled: !!selectedSessionId,
  });

  return (
    <AppShell projectId={projectId}>
      <PageHeader
        title="Gateway Sessions"
        subtitle="Monitor live execution contexts, taint tracking state, and tool call histories."
      />

      {isLoading ? (
        <div className="p-8 text-center text-text-muted">Loading gateway sessions...</div>
      ) : sessions.length === 0 ? (
        <EmptyState
          icon={Layers}
          title="No Active or Past Sessions"
          description="When evaluations or agent tasks execute through the gateway, their isolated sessions will appear here."
        />
      ) : (
        <div className="grid grid-cols-12 gap-6">
          {/* Sessions List */}
          <div className="col-span-12 lg:col-span-5 space-y-3">
            <h3 className="text-xs font-semibold text-text-muted uppercase tracking-wider px-1">
              Sessions ({sessions.length})
            </h3>
            <div className="space-y-2">
              {sessions.map((s: any) => {
                const isSelected = selectedSessionId === s.id;
                return (
                  <button
                    key={s.id}
                    onClick={() => setSelectedSessionId(s.id)}
                    className={`w-full text-left p-4 rounded-card border transition-all ${
                      isSelected
                        ? "border-primary bg-surface-card shadow-sm ring-1 ring-primary/20"
                        : "border-border bg-surface-card hover:border-text-muted/40"
                    }`}
                  >
                    <div className="flex items-center justify-between mb-1.5">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-text-primary">
                          {s.id.slice(0, 8)}...
                        </span>
                        <StatusBadge status={s.status} />
                      </div>
                      {s.is_tainted ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-chip text-[11px] font-bold bg-danger-soft text-danger">
                          <AlertTriangle className="w-3 h-3" /> TAINTED
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-chip text-[11px] font-bold bg-success-soft text-success">
                          <CheckCircle className="w-3 h-3" /> CLEAN
                        </span>
                      )}
                    </div>

                    {s.taint_reason && (
                      <p className="text-xs text-danger font-medium line-clamp-1 mb-2">
                        {s.taint_reason}
                      </p>
                    )}

                    <div className="flex items-center justify-between text-xs text-text-muted">
                      <span>Calls: {s.total_calls ?? 0}</span>
                      <span>{new Date(s.created_at).toLocaleTimeString()}</span>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Session Detail & Tool Calls */}
          <div className="col-span-12 lg:col-span-7">
            {selectedSession ? (
              <div className="bg-surface-card border border-border rounded-card p-5 space-y-5">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-4 border-b border-border">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="font-mono text-sm font-bold text-text-primary">
                        Session {selectedSession.id}
                      </h3>
                      <CopyButton text={selectedSession.id} />
                    </div>
                    <p className="text-xs text-text-muted mt-1">
                      Created: {new Date(selectedSession.created_at).toLocaleString()}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={selectedSession.status} />
                    {selectedSession.is_tainted && (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-chip text-xs font-bold bg-danger-soft text-danger">
                        TAINTED
                      </span>
                    )}
                  </div>
                </div>

                {/* Metadata summary */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-surface-muted/40 p-3 rounded-control text-xs">
                  <div>
                    <span className="text-text-muted block">Total Calls</span>
                    <span className="font-semibold text-text-primary text-sm">
                      {selectedSession.total_calls ?? 0}
                    </span>
                  </div>
                  <div>
                    <span className="text-text-muted block">Taint State</span>
                    <span className="font-semibold text-text-primary text-sm">
                      {selectedSession.is_tainted ? "Tainted" : "Clean"}
                    </span>
                  </div>
                  <div>
                    <span className="text-text-muted block">Enforcement Mode</span>
                    <span className="font-semibold text-text-primary text-sm capitalize">
                      {selectedSession.enforcement_mode || "enforce"}
                    </span>
                  </div>
                  <div>
                    <span className="text-text-muted block">Policy ID</span>
                    <span className="font-mono text-text-primary truncate block text-xs">
                      {selectedSession.policy_id ? selectedSession.policy_id.slice(0, 8) + "..." : "none"}
                    </span>
                  </div>
                </div>

                {/* Calls timeline */}
                <div>
                  <h4 className="text-xs font-semibold text-text-muted uppercase tracking-wider mb-3">
                    Tool Calls in Session
                  </h4>
                  {callsLoading ? (
                    <p className="text-xs text-text-muted">Loading calls...</p>
                  ) : callsData && callsData.length > 0 ? (
                    <div className="space-y-3">
                      {callsData.map((call: any, idx: number) => (
                        <div
                          key={call.id || idx}
                          className="border border-border rounded-control p-3 bg-surface text-xs space-y-2"
                        >
                          <div className="flex items-center justify-between">
                            <div className="flex items-center gap-2">
                              <span className="font-mono text-text-muted">#{idx + 1}</span>
                              <span className="font-mono font-bold text-text-primary">
                                {call.tool_name}
                              </span>
                              <StatusBadge status={call.status} />
                            </div>
                            <span className="text-text-muted">
                              {call.execution_time_ms ? `${call.execution_time_ms}ms` : ""}
                            </span>
                          </div>

                          {call.decision_reason && (
                            <p className="text-text-secondary text-[11px]">
                              Reason: {call.decision_reason}
                            </p>
                          )}

                          {call.arguments && (
                            <JsonViewer data={call.arguments} label="Arguments" defaultExpanded={false} />
                          )}
                          {call.result && (
                            <JsonViewer data={call.result} label="Output" defaultExpanded={false} />
                          )}
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-text-muted italic">No tool calls recorded in this session yet.</p>
                  )}
                </div>
              </div>
            ) : (
              <div className="border border-dashed border-border rounded-card p-12 text-center text-text-muted text-sm">
                Select a session on the left to view execution trace and security state.
              </div>
            )}
          </div>
        </div>
      )}
    </AppShell>
  );
}
