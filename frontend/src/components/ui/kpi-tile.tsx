import React from "react";

export type KpiFamily = "reliability" | "security" | "cost" | "latency" | "neutral";

interface KpiTileProps {
  label: string;
  value: string | number | null | undefined;
  family?: KpiFamily;
  subtitle?: string;
  badge?: string;
  borderSide?: "top" | "left" | string;
  borderColor?: "primary" | "danger" | "warning" | "success" | "neutral" | string;
}

export function KpiTile({
  label,
  value,
  family = "neutral",
  subtitle,
  badge,
  borderSide = "top",
  borderColor,
}: KpiTileProps) {
  let borderTopColor = "border-t-[#5F6672]"; // neutral
  if (family === "reliability" || borderColor === "primary" || borderColor === "success") {
    borderTopColor = "border-t-[#2F6F6B]"; // teal
  }
  if (family === "security" || borderColor === "danger") {
    borderTopColor = "border-t-[#B5483F]"; // terracotta
  }
  if (family === "cost" || borderColor === "warning") {
    borderTopColor = "border-t-[#B7791F]"; // ochre
  }
  if (family === "latency") {
    borderTopColor = "border-t-[#4B5FA8]"; // indigo
  }

  const displayVal = value !== null && value !== undefined && value !== "" ? value : "—";

  return (
    <div className={`bg-surface rounded-card border border-border border-t-[3px] ${borderTopColor} p-4 shadow-sm flex flex-col justify-between`}>
      <div className="flex items-center justify-between">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-text-muted">
          {label}
        </span>
        {badge && (
          <span className="text-[10px] bg-surface-muted px-1.5 py-0.5 rounded text-text-muted">
            {badge}
          </span>
        )}
      </div>
      <div className="mt-2 text-2xl font-semibold text-text tracking-tight">
        {displayVal}
      </div>
      {subtitle && (
        <div className="mt-1 text-xs text-text-muted">
          {subtitle}
        </div>
      )}
    </div>
  );
}
