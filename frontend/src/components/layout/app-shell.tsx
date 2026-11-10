"use client";

import React, { useEffect, useState } from "react";
import Link from "next/navigation";
import { usePathname, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bot,
  CheckCircle2,
  Database,
  FileCode2,
  FileText,
  FlaskConical,
  Key,
  Layers,
  Lock,
  LogOut,
  PlaySquare,
  Settings,
  Shield,
  ShieldAlert,
  Users,
  Wrench,
} from "lucide-react";
import { apiClient } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";

interface AppShellProps {
  projectId?: string;
  children: React.ReactNode;
}

export function AppShell({ projectId, children }: AppShellProps) {
  const pathname = usePathname();
  const router = useRouter();

  // Project switcher query
  const { data: projects = [] } = useQuery({
    queryKey: queryKeys.projects.all(),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects");
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
  });

  // Current user query
  const { data: user } = useQuery({
    queryKey: queryKeys.auth.me(),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/auth/me");
      return res.data || null;
    },
  });

  // Pending approvals counter query (polls 10s)
  const { data: approvals = [] } = useQuery({
    queryKey: projectId ? queryKeys.approvals.all(projectId) : ["none"],
    queryFn: async () => {
      if (!projectId) return [];
      const res = await apiClient.GET("/api/v1/projects/{project_id}/approvals", {
        params: { path: { project_id: projectId } },
      });
      return res.data || [];
    },
    enabled: !!projectId,
    refetchInterval: 10000,
  });

  const pendingApprovalsCount = approvals.filter((a: any) => a.status === "pending").length;

  const handleLogout = async () => {
    try {
      await apiClient.POST("/api/v1/auth/logout");
    } finally {
      router.push("/login");
    }
  };

  const navItems = projectId
    ? [
        { label: "Dashboard", href: `/projects/${projectId}`, icon: Activity },
        { label: "Evaluation Runs", href: `/projects/${projectId}/runs`, icon: PlaySquare },
        { label: "Experiments", href: `/projects/${projectId}/experiments`, icon: FlaskConical },
        { label: "Agents", href: `/projects/${projectId}/agents`, icon: Bot },
        { label: "Datasets", href: `/projects/${projectId}/datasets`, icon: Database },
        { label: "Security Policies", href: `/projects/${projectId}/policies`, icon: Shield },
        { label: "Tool Registry", href: `/projects/${projectId}/tools`, icon: Wrench },
        { label: "Gateway Sessions", href: `/projects/${projectId}/sessions`, icon: Layers },
        {
          label: "Approvals",
          href: `/projects/${projectId}/approvals`,
          icon: CheckCircle2,
          badge: pendingApprovalsCount > 0 ? pendingApprovalsCount : undefined,
        },
        { label: "Security Events", href: `/projects/${projectId}/events`, icon: ShieldAlert },
        { label: "Audit Trail", href: `/projects/${projectId}/audit`, icon: FileText },
        { label: "CI Gates", href: `/projects/${projectId}/ci`, icon: FileCode2 },
        { label: "Settings", href: `/projects/${projectId}/settings`, icon: Settings },
      ]
    : [];

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-background">
      {/* Sidebar (232px, sage tint #E8EEEB) */}
      <aside className="w-[232px] flex-shrink-0 bg-sidebar border-r border-border flex flex-col justify-between">
        <div className="flex flex-col h-full">
          {/* Logo */}
          <div className="h-[56px] flex items-center px-4 border-b border-border bg-sidebar gap-2">
            <div className="w-6 h-6 rounded bg-primary flex items-center justify-center text-white font-bold text-xs">
              AG
            </div>
            <span className="font-semibold text-sm tracking-tight text-sidebar-text">
              AgentGuard AI
            </span>
          </div>

          {/* Navigation Links */}
          <nav className="flex-1 overflow-y-auto py-3 px-2 space-y-1">
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = pathname === item.href || (item.href !== `/projects/${projectId}` && pathname.startsWith(item.href));

              return (
                <a
                  key={item.href}
                  href={item.href}
                  className={`flex items-center justify-between px-3 py-2 rounded text-xs font-medium transition-all ${
                    isActive
                      ? "bg-primary-soft text-primary font-semibold border-l-[2px] border-primary"
                      : "text-sidebar-text hover:bg-[#DDE5E1]"
                  }`}
                >
                  <div className="flex items-center gap-2.5">
                    <Icon className="w-4 h-4 flex-shrink-0" strokeWidth={1.75} />
                    <span>{item.label}</span>
                  </div>
                  {item.badge !== undefined && (
                    <span className="bg-warning text-white text-[10px] px-1.5 py-0.2 rounded-full font-bold">
                      {item.badge}
                    </span>
                  )}
                </a>
              );
            })}
          </nav>

          {/* User profile / Logout */}
          <div className="p-3 border-t border-border flex items-center justify-between bg-sidebar">
            <div className="flex flex-col truncate pr-2">
              <span className="text-xs font-semibold text-sidebar-text truncate">
                {user?.full_name || "AgentGuard User"}
              </span>
              <span className="text-[11px] text-text-muted truncate">{user?.email}</span>
            </div>
            <button
              onClick={handleLogout}
              type="button"
              className="p-1.5 text-text-muted hover:text-danger rounded hover:bg-surface-muted transition-colors"
              title="Logout"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        {/* Topbar (56px white) */}
        <header className="h-[56px] bg-surface border-b border-border flex items-center justify-between px-6 flex-shrink-0">
          <div className="flex items-center gap-3">
            {projectId && (
              <div className="flex items-center gap-2 text-xs">
                <span className="text-text-muted">Project:</span>
                <select
                  value={projectId}
                  onChange={(e) => router.push(`/projects/${e.target.value}`)}
                  className="bg-surface-muted border border-border rounded px-2.5 py-1 text-xs font-medium text-text focus:outline-none focus:border-primary"
                >
                  {projects.map((p: any) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>
          <div className="flex items-center gap-4 text-xs">
            <span className="text-[11px] font-mono bg-surface-muted px-2 py-0.5 rounded text-text-muted border border-border">
              Phase 7-10 Local
            </span>
          </div>
        </header>

        {/* Page Content Viewport */}
        <main className="flex-1 overflow-y-auto p-6 max-w-[1200px] w-full">
          {children}
        </main>
      </div>
    </div>
  );
}
