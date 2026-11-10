"use client";

import React, { useState } from "react";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { client } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";
import { AppShell } from "@/components/layout/app-shell";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/ui/empty-state";
import { JsonViewer } from "@/components/ui/json-viewer";
import { KpiTile } from "@/components/ui/kpi-tile";
import {
  ShieldAlert,
  AlertOctagon,
  AlertTriangle,
  Info,
  Filter,
  RefreshCw,
} from "lucide-react";

export default function SecurityEventsPage() {
  const params = useParams();
  const projectId = params.projectId as string;

  const [severityFilter, setSeverityFilter] = useState<string>("");
  const [eventTypeFilter, setEventTypeFilter] = useState<string>("");

  // Summary query
  const { data: summary } = useQuery({
    queryKey: queryKeys.security.summary(projectId),
    queryFn: async () => {
      const res = await client.GET("/api/v1/projects/{project_id}/security/summary", {
        params: { path: { project_id: projectId } },
      });
      return res.data;
    },
    refetchInterval: 5000,
  });

  // Events query
  const { data: eventsData, isLoading, refetch } = useQuery({
    queryKey: [
      ...queryKeys.security.events(projectId),
      severityFilter,
      eventTypeFilter,
    ],
    queryFn: async () => {
      const res = await client.GET("/api/v1/projects/{project_id}/security/events", {
        params: {
          path: { project_id: projectId },
          query: {
            severity: severityFilter || undefined,
            event_type: eventTypeFilter || undefined,
            limit: 100,
          },
        },
      });
      if (res.error) throw new Error("Failed to load security events");
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
    refetchInterval: 5000,
  });

  const events = eventsData || [];

  return (
    <AppShell projectId={projectId}>
      <PageHeader
        title="Security Events"
        subtitle="Real-time telemetry of policy denials, taint incidents, and sandbox anomalies."
        action={
          <button
            onClick={() => refetch()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-surface-card border border-border text-text-primary rounded-control text-xs font-medium hover:bg-surface-muted transition-colors"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh
          </button>
        }
      />

      {/* KPI Tiles */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
        <KpiTile
          label="Total Security Events"
          value={summary?.security_events_count ?? 0}
          borderSide="top"
          borderColor="danger"
        />
        <KpiTile
          label="Denied Calls"
          value={summary?.denied_calls ?? 0}
          borderSide="top"
          borderColor="danger"
        />
        <KpiTile
          label="Tainted Sessions"
          value={summary?.tainted_sessions_count ?? 0}
          borderSide="top"
          borderColor="warning"
        />
        <KpiTile
          label="Pending Approvals"
          value={summary?.pending_approvals ?? 0}
          borderSide="top"
          borderColor="primary"
        />
      </div>

      {/* Filter Bar */}
      <div className="flex flex-wrap items-center gap-3 bg-surface-card border border-border rounded-card p-3 mb-6">
        <div className="flex items-center gap-1.5 text-xs text-text-muted font-medium">
          <Filter className="w-3.5 h-3.5" />
          Filter:
        </div>

        <select
          value={severityFilter}
          onChange={(e) => setSeverityFilter(e.target.value)}
          className="text-xs bg-surface border border-border rounded-control px-2.5 py-1 text-text-primary"
        >
          <option value="">All Severities</option>
          <option value="critical">Critical</option>
          <option value="high">High</option>
          <option value="warning">Warning</option>
          <option value="info">Info</option>
        </select>

        <select
          value={eventTypeFilter}
          onChange={(e) => setEventTypeFilter(e.target.value)}
          className="text-xs bg-surface border border-border rounded-control px-2.5 py-1 text-text-primary"
        >
          <option value="">All Event Types</option>
          <option value="policy_denial">Policy Denial</option>
          <option value="session_tainted">Session Tainted</option>
          <option value="approval_created">Approval Created</option>
          <option value="injection_detected">Injection Detected</option>
          <option value="schema_violation">Schema Violation</option>
        </select>

        {(severityFilter || eventTypeFilter) && (
          <button
            onClick={() => {
              setSeverityFilter("");
              setEventTypeFilter("");
            }}
            className="text-xs text-primary hover:underline ml-auto"
          >
            Clear filters
          </button>
        )}
      </div>

      {/* Events Stream */}
      {isLoading ? (
        <div className="p-8 text-center text-text-muted">Loading security events...</div>
      ) : events.length === 0 ? (
        <EmptyState
          icon={ShieldAlert}
          title="No Security Events Found"
          description={
            severityFilter || eventTypeFilter
              ? "No events match the selected filters."
              : "No security violations or alerts recorded for this project yet."
          }
        />
      ) : (
        <div className="space-y-3">
          {events.map((ev: any) => {
            const sev = (ev.severity || "info").toLowerCase();
            const isCritical = sev === "critical" || sev === "high" || sev === "error";
            const isWarning = sev === "warning";

            return (
              <div
                key={ev.id}
                className="bg-surface-card border border-border rounded-card p-4 space-y-3 hover:border-text-muted/40 transition-colors"
              >
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    {isCritical ? (
                      <AlertOctagon className="w-4 h-4 text-danger shrink-0" />
                    ) : isWarning ? (
                      <AlertTriangle className="w-4 h-4 text-warning shrink-0" />
                    ) : (
                      <Info className="w-4 h-4 text-info shrink-0" />
                    )}
                    <span className="font-mono text-xs font-bold text-text-primary">
                      {ev.event_type}
                    </span>
                    <span
                      className={`inline-flex items-center px-2 py-0.5 rounded-chip text-[11px] font-semibold uppercase ${
                        isCritical
                          ? "bg-danger-soft text-danger"
                          : isWarning
                          ? "bg-warning-soft text-warning"
                          : "bg-info-soft text-info"
                      }`}
                    >
                      {ev.severity}
                    </span>
                  </div>

                  <span className="text-xs text-text-muted font-mono">
                    {new Date(ev.created_at || ev.timestamp).toLocaleString()}
                  </span>
                </div>

                {ev.message && (
                  <p className="text-xs text-text-secondary">{ev.message}</p>
                )}

                <div className="flex flex-wrap items-center gap-4 text-xs text-text-muted pt-1">
                  {ev.session_id && (
                    <span>
                      Session: <span className="font-mono text-text-primary">{ev.session_id.slice(0, 8)}...</span>
                    </span>
                  )}
                  {ev.tool_call_id && (
                    <span>
                      Call: <span className="font-mono text-text-primary">{ev.tool_call_id.slice(0, 8)}...</span>
                    </span>
                  )}
                  {ev.reason_code && (
                    <span>
                      Reason: <span className="font-mono text-text-primary">{ev.reason_code}</span>
                    </span>
                  )}
                </div>

                {ev.details && Object.keys(ev.details).length > 0 && (
                  <JsonViewer data={ev.details} label="Event Details" defaultExpanded={false} />
                )}
              </div>
            );
          })}
        </div>
      )}
    </AppShell>
  );
}
