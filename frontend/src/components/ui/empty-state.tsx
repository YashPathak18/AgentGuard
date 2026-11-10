import React from "react";

interface EmptyStateProps {
  title: string;
  description: string;
  icon?: React.ComponentType<{ className?: string }> | React.ReactNode;
  action?: React.ReactNode;
}

export function EmptyState({ title, description, icon: Icon, action }: EmptyStateProps) {
  return (
    <div className="bg-surface border border-dashed border-border rounded-card p-12 text-center my-6 flex flex-col items-center justify-center">
      {Icon && (
        <div className="mb-3 text-text-muted">
          {typeof Icon === "function" ? <Icon className="w-8 h-8 mx-auto" /> : Icon}
        </div>
      )}
      <h3 className="text-base font-semibold text-text">{title}</h3>
      <p className="text-sm text-text-muted mt-1 max-w-md">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
