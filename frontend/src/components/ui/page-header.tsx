import React from "react";

interface PageHeaderProps {
  title: string;
  description?: string;
  subtitle?: string;
  action?: React.ReactNode;
}

export function PageHeader({ title, description, subtitle, action }: PageHeaderProps) {
  const desc = description || subtitle;
  return (
    <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 pb-6 mb-6 border-b border-border">
      <div>
        <h1 className="text-[22px] font-semibold text-text leading-tight">{title}</h1>
        {desc && <p className="text-sm text-text-muted mt-1">{desc}</p>}
      </div>
      {action && <div className="flex items-center gap-2">{action}</div>}
    </div>
  );
}
