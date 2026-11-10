"use client";

import React, { useState } from "react";
import { useParams } from "next/navigation";
import { useQuery, useMutation } from "@tanstack/react-query";
import { client } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";
import { AppShell } from "@/components/layout/app-shell";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/ui/empty-state";
import { JsonViewer } from "@/components/ui/json-viewer";
import { CopyButton } from "@/components/ui/copy-button";
import {
  FileText,
  ShieldCheck,
  AlertTriangle,
  CheckCircle2,
  RefreshCw,
  Hash,
  ChevronDown,
  ChevronRight,
} from "lucide-react";

export default function AuditPage() {
  const params = useParams();
  const projectId = params.projectId as string;

  const [expandedRows, setExpandedRows] = useState<Record<string, boolean>>({});

  const toggleRow = (id: string) => {
    setExpandedRows((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  // Audit events query
  const { data: eventsData, isLoading, refetch } = useQuery({
    queryKey: queryKeys.audit.events(projectId),
    queryFn: async () => {
      const res = await client.GET("/api/v1/audit-events", {
        params: {
          query: {
            project_id: projectId,
            limit: 100,
          },
        },
      });
      if (res.error) throw new Error("Failed to load audit events");
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
  });

  // Verify chain mutation
  const verifyMutation = useMutation({
    mutationFn: async () => {
      const res = await client.GET("/api/v1/audit/verify");
      if (res.error) throw new Error("Failed to verify audit log");
      return res.data;
    },
  });

  const events = eventsData || [];

  return (
    <AppShell projectId={projectId}>
      <PageHeader
        title="Audit Trail"
        subtitle="Tamper-evident, hash-chained cryptographic ledger of every mutation and security decision."
        action={
          <div className="flex items-center gap-2">
            <button
              onClick={() => verifyMutation.mutate()}
              disabled={verifyMutation.isPending}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary text-text-inverse rounded-control text-xs font-semibold hover:bg-primary/90 disabled:opacity-50 transition-colors"
            >
              <ShieldCheck className="w-4 h-4" />
              {verifyMutation.isPending ? "Verifying Chain..." : "Verify Hash Chain"}
            </button>
            <button
              onClick={() => refetch()}
              className="p-1.5 text-text-muted hover:text-text-primary rounded-control border border-border"
            >
              <RefreshCw className="w-4 h-4" />
            </button>
          </div>
        }
      />

      {/* Verification Result Banner */}
      {verifyMutation.data && (
        <div
          className={`p-4 rounded-card border mb-6 flex items-start gap-3 ${
            verifyMutation.data.verified
              ? "bg-success-soft/30 border-success/30 text-success"
              : "bg-danger-soft/30 border-danger/30 text-danger"
          }`}
        >
          {verifyMutation.data.verified ? (
            <CheckCircle2 className="w-5 h-5 shrink-0 mt-0.5" />
          ) : (
            <AlertTriangle className="w-5 h-5 shrink-0 mt-0.5" />
          )}
          <div className="space-y-1 text-xs text-text-primary">
            <div className="font-bold text-sm">
              {verifyMutation.data.verified
                ? "Cryptographic Hash Chain Verified Valid"
                : "Hash Chain Verification Failed!"}
            </div>
            <p className="text-text-secondary">
              Total events verified: <strong>{verifyMutation.data.total_events}</strong>.
              {verifyMutation.data.head_hash && (
                <span className="ml-2 font-mono text-[11px]">
                  Head: {verifyMutation.data.head_hash.slice(0, 16)}...
                </span>
              )}
            </p>
            {verifyMutation.data.reason && (
              <p className="text-danger font-medium">{verifyMutation.data.reason}</p>
            )}
          </div>
        </div>
      )}

      {isLoading ? (
        <div className="p-8 text-center text-text-muted">Loading audit ledger...</div>
      ) : events.length === 0 ? (
        <EmptyState
          icon={FileText}
          title="No Audit Records"
          description="Mutations performed on this project will be recorded to the tamper-evident log."
        />
      ) : (
        <div className="bg-surface-card border border-border rounded-card overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-surface-muted border-b border-border text-text-muted uppercase text-[10px] tracking-wider">
                <tr>
                  <th className="py-2.5 px-3 w-10"></th>
                  <th className="py-2.5 px-3">Seq</th>
                  <th className="py-2.5 px-3">Timestamp</th>
                  <th className="py-2.5 px-3">Actor</th>
                  <th className="py-2.5 px-3">Action</th>
                  <th className="py-2.5 px-3">Target</th>
                  <th className="py-2.5 px-3 font-mono">Event Hash</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {events.map((ev: any) => {
                  const isExpanded = !!expandedRows[ev.id];
                  return (
                    <React.Fragment key={ev.id}>
                      <tr
                        onClick={() => toggleRow(ev.id)}
                        className="hover:bg-surface-muted/40 cursor-pointer transition-colors"
                      >
                        <td className="py-2 px-3 text-text-muted">
                          {isExpanded ? (
                            <ChevronDown className="w-3.5 h-3.5" />
                          ) : (
                            <ChevronRight className="w-3.5 h-3.5" />
                          )}
                        </td>
                        <td className="py-2 px-3 font-mono font-bold text-text-primary">
                          #{ev.sequence_number}
                        </td>
                        <td className="py-2 px-3 text-text-muted whitespace-nowrap">
                          {new Date(ev.timestamp).toLocaleString()}
                        </td>
                        <td className="py-2 px-3">
                          <span className="px-1.5 py-0.5 rounded-chip text-[11px] bg-surface-muted font-medium text-text-secondary">
                            {ev.actor_type}:{ev.actor_id?.slice(0, 8)}
                          </span>
                        </td>
                        <td className="py-2 px-3 font-semibold text-text-primary">
                          {ev.action}
                        </td>
                        <td className="py-2 px-3">
                          <span className="font-mono text-text-secondary text-[11px]">
                            {ev.target_type}
                            {ev.target_id ? `:${ev.target_id.slice(0, 8)}` : ""}
                          </span>
                        </td>
                        <td className="py-2 px-3 font-mono text-text-muted text-[11px]">
                          <span title={ev.event_hash}>
                            {ev.event_hash?.slice(0, 10)}...
                          </span>
                        </td>
                      </tr>

                      {isExpanded && (
                        <tr className="bg-surface-muted/20">
                          <td colSpan={7} className="p-4 space-y-3">
                            <div className="grid grid-cols-2 gap-4 text-xs">
                              <div>
                                <span className="text-text-muted block text-[11px]">Previous Hash</span>
                                <div className="flex items-center gap-1 font-mono text-[11px] text-text-secondary">
                                  <span>{ev.prev_hash}</span>
                                  <CopyButton text={ev.prev_hash} />
                                </div>
                              </div>
                              <div>
                                <span className="text-text-muted block text-[11px]">Current Event Hash</span>
                                <div className="flex items-center gap-1 font-mono text-[11px] text-text-secondary">
                                  <span>{ev.event_hash}</span>
                                  <CopyButton text={ev.event_hash} />
                                </div>
                              </div>
                            </div>

                            {ev.payload && (
                              <JsonViewer data={ev.payload} label="Event Payload" defaultExpanded={true} />
                            )}
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </AppShell>
  );
}
