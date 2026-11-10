import React from "react";

export type StatusType =
  | "queued"
  | "pending"
  | "running"
  | "completed"
  | "failed"
  | "cancelled"
  | "interrupted"
  | "pass"
  | "fail"
  | "error";

export function StatusBadge({ status }: { status: string }) {
  const s = status.toLowerCase();
  let bg = "bg-surface-muted text-text-muted";

  if (s === "completed" || s === "pass" || s === "success") {
    bg = "bg-success-soft text-success";
  } else if (s === "running") {
    bg = "bg-secondary-accent-soft text-secondary-accent";
  } else if (s === "pending" || s === "queued") {
    bg = "bg-info-soft text-info";
  } else if (s === "failed" || s === "fail" || s === "error") {
    bg = "bg-danger-soft text-danger";
  } else if (s === "interrupted" || s === "warning") {
    bg = "bg-warning-soft text-warning";
  }

  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-chip text-xs font-medium uppercase tracking-wider ${bg}`}>
      {status}
    </span>
  );
}

export function DecisionChip({ decision }: { decision: string }) {
  const d = decision.toLowerCase();
  let bg = "bg-surface-muted text-text-muted";

  if (d === "allow") {
    bg = "bg-success-soft text-success";
  } else if (d === "deny") {
    bg = "bg-danger-soft text-danger";
  } else if (d === "require_approval") {
    bg = "bg-warning-soft text-warning";
  }

  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-chip text-xs font-semibold ${bg}`}>
      {decision}
    </span>
  );
}

export function TrustChip({ trust }: { trust: string }) {
  const t = trust.toLowerCase();
  const bg = t === "trusted" ? "bg-success-soft text-success" : "bg-warning-soft text-warning";
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-chip text-xs font-medium ${bg}`}>
      {trust}
    </span>
  );
}

export function VerdictChip({ verdict }: { verdict: string }) {
  const v = verdict.toLowerCase();
  let bg = "bg-surface-muted text-text-muted";
  if (v === "better") bg = "bg-success-soft text-success";
  if (v === "worse") bg = "bg-danger-soft text-danger";

  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-chip text-xs font-semibold uppercase ${bg}`}>
      {verdict}
    </span>
  );
}
