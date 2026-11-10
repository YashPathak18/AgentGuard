"use client";

import React, { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { CopyButton } from "./copy-button";

interface JsonViewerProps {
  data: any;
  title?: string;
  label?: string;
  defaultExpanded?: boolean;
}

export function JsonViewer({ data, title = "JSON", label, defaultExpanded = false }: JsonViewerProps) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  const displayTitle = label || title;
  const formatted = JSON.stringify(data, null, 2);

  return (
    <div className="border border-border rounded-card bg-surface-muted overflow-hidden text-xs my-2">
      <div className="flex items-center justify-between px-3 py-2 bg-surface border-b border-border">
        <button
          onClick={() => setExpanded(!expanded)}
          type="button"
          className="flex items-center gap-1.5 font-medium text-text hover:text-primary"
        >
          {expanded ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
          <span>{displayTitle}</span>
        </button>
        <CopyButton text={formatted} label="Copy" />
      </div>
      {expanded && (
        <pre className="p-3 font-mono text-[11px] overflow-x-auto text-text leading-relaxed">
          {formatted}
        </pre>
      )}
    </div>
  );
}
