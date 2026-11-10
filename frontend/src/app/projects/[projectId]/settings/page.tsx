"use client";

import React, { use, useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Key, Users, Plus, Trash2, ShieldCheck, Check, Copy } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { PageHeader } from "@/components/ui/page-header";
import { DataTable } from "@/components/ui/data-table";
import { CopyButton } from "@/components/ui/copy-button";
import { apiClient } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";

export default function SettingsPage({ params }: { params: Promise<{ projectId: string }> }) {
  const resolvedParams = use(params);
  const projectId = resolvedParams.projectId;
  const queryClient = useQueryClient();

  // API Key creation modal
  const [showKeyModal, setShowKeyModal] = useState(false);
  const [keyName, setKeyName] = useState("");
  const [keyScopes, setKeyScopes] = useState("ci:run");
  const [createdKeyRaw, setCreatedKeyRaw] = useState<string | null>(null);
  const [keyError, setKeyError] = useState<string | null>(null);

  // Add member modal
  const [showMemberModal, setShowMemberModal] = useState(false);
  const [memberEmail, setMemberEmail] = useState("");
  const [memberRole, setMemberRole] = useState("editor");
  const [canApprove, setCanApprove] = useState(false);
  const [memberError, setMemberError] = useState<string | null>(null);

  // Query members
  const { data: members = [] } = useQuery({
    queryKey: queryKeys.projects.members(projectId),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/members", {
        params: { path: { project_id: projectId } },
      });
      return res.data || [];
    },
  });

  // Query API keys
  const { data: apiKeys = [] } = useQuery({
    queryKey: queryKeys.projects.apiKeys(projectId),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects/{project_id}/api-keys", {
        params: { path: { project_id: projectId } },
      });
      return res.data || [];
    },
  });

  // Create API Key Mutation
  const createKeyMutation = useMutation({
    mutationFn: async () => {
      setKeyError(null);
      const scopesArr = keyScopes.split(",").map((s) => s.trim()).filter(Boolean);
      const res = await apiClient.POST("/api/v1/projects/{project_id}/api-keys", {
        params: { path: { project_id: projectId } },
        body: { name: keyName, scopes: scopesArr },
      });
      if (res.error) throw new Error((res.error as any).detail || "Failed to create API key");
      return res.data;
    },
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: queryKeys.projects.apiKeys(projectId) });
      setCreatedKeyRaw((data as any).raw_key || null);
      setKeyName("");
    },
    onError: (err: any) => setKeyError(err.message),
  });

  // Revoke API Key Mutation
  const revokeKeyMutation = useMutation({
    mutationFn: async (keyId: string) => {
      const res = await apiClient.DELETE("/api/v1/projects/{project_id}/api-keys/{key_id}", {
        params: { path: { project_id: projectId, key_id: keyId } },
      });
      if (res.error) throw new Error((res.error as any).detail || "Failed to revoke key");
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.projects.apiKeys(projectId) });
    },
  });

  // Add Member Mutation
  const addMemberMutation = useMutation({
    mutationFn: async () => {
      setMemberError(null);
      const res = await apiClient.POST("/api/v1/projects/{project_id}/members", {
        params: { path: { project_id: projectId } },
        body: { email: memberEmail, role: memberRole, can_approve: canApprove },
      });
      if (res.error) throw new Error((res.error as any).detail || "Failed to add member");
      return res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.projects.members(projectId) });
      setShowMemberModal(false);
      setMemberEmail("");
    },
    onError: (err: any) => setMemberError(err.message),
  });

  return (
    <AppShell projectId={projectId}>
      <PageHeader
        title="Project Settings"
        description="Manage project members, access roles, approval permissions, and CI API keys."
      />

      <div className="space-y-8">
        {/* Members & Approvers Section */}
        <div className="bg-surface border border-border rounded-card p-6 shadow-sm">
          <div className="flex items-center justify-between pb-4 border-b border-border mb-4">
            <div>
              <h2 className="text-sm font-semibold text-text flex items-center gap-2">
                <Users className="w-4 h-4 text-primary" />
                <span>Project Members & Permissions</span>
              </h2>
              <p className="text-xs text-text-muted mt-0.5">
                Users with can_approve permission can authorize paused side-effect tool calls.
              </p>
            </div>
            <button
              onClick={() => setShowMemberModal(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary text-white text-xs font-medium rounded-btn hover:bg-primary-hover"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Add Member</span>
            </button>
          </div>

          {showMemberModal && (
            <div className="p-4 bg-surface-muted border border-border rounded-card mb-4 max-w-md">
              <h3 className="text-xs font-semibold text-text mb-2">Add Member</h3>
              {memberError && <div className="text-xs text-danger mb-2">{memberError}</div>}
              <div className="space-y-2">
                <div>
                  <label className="block text-[11px] font-medium text-text mb-1">User Email</label>
                  <input
                    type="email"
                    value={memberEmail}
                    onChange={(e) => setMemberEmail(e.target.value)}
                    placeholder="teammate@company.com"
                    className="w-full px-2.5 py-1.5 bg-surface border border-border rounded text-xs"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-medium text-text mb-1">Role</label>
                  <select
                    value={memberRole}
                    onChange={(e) => setMemberRole(e.target.value)}
                    className="w-full px-2.5 py-1.5 bg-surface border border-border rounded text-xs"
                  >
                    <option value="viewer">Viewer (Read-only)</option>
                    <option value="editor">Editor (Run evaluations)</option>
                    <option value="owner">Owner (Full access)</option>
                  </select>
                </div>
                <div className="flex items-center gap-2 pt-1">
                  <input
                    type="checkbox"
                    id="canApprove"
                    checked={canApprove}
                    onChange={(e) => setCanApprove(e.target.checked)}
                    className="rounded border-border text-primary"
                  />
                  <label htmlFor="canApprove" className="text-xs text-text">
                    Can approve tool calls (require_approval decisions)
                  </label>
                </div>
                <div className="flex justify-end gap-2 pt-2">
                  <button
                    type="button"
                    onClick={() => setShowMemberModal(false)}
                    className="px-2.5 py-1 text-xs border border-border rounded bg-surface"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    disabled={!memberEmail.trim() || addMemberMutation.isPending}
                    onClick={() => addMemberMutation.mutate()}
                    className="px-3 py-1 text-xs bg-primary text-white rounded font-medium hover:bg-primary-hover disabled:opacity-50"
                  >
                    {addMemberMutation.isPending ? "Adding..." : "Add"}
                  </button>
                </div>
              </div>
            </div>
          )}

          <DataTable
            data={members}
            emptyMessage="No members found in this project."
            columns={[
              {
                key: "email",
                header: "User",
                render: (m) => (
                  <div>
                    <div className="font-medium text-text">{m.full_name || m.email}</div>
                    <div className="text-[11px] text-text-muted">{m.email}</div>
                  </div>
                ),
              },
              {
                key: "role",
                header: "Role",
                render: (m) => (
                  <span className="text-xs font-semibold uppercase bg-surface-muted px-2 py-0.5 rounded text-text">
                    {m.role}
                  </span>
                ),
              },
              {
                key: "can_approve",
                header: "Can Approve",
                render: (m) =>
                  m.can_approve ? (
                    <span className="inline-flex items-center gap-1 text-xs text-success font-medium">
                      <Check className="w-3.5 h-3.5" />
                      <span>Approver</span>
                    </span>
                  ) : (
                    <span className="text-xs text-text-muted">—</span>
                  ),
              },
            ]}
          />
        </div>

        {/* API Keys Section */}
        <div className="bg-surface border border-border rounded-card p-6 shadow-sm">
          <div className="flex items-center justify-between pb-4 border-b border-border mb-4">
            <div>
              <h2 className="text-sm font-semibold text-text flex items-center gap-2">
                <Key className="w-4 h-4 text-primary" />
                <span>Scoped API Keys</span>
              </h2>
              <p className="text-xs text-text-muted mt-0.5">
                API keys used by CI/CD pipelines to evaluate agents via the agentguard-ci CLI.
              </p>
            </div>
            <button
              onClick={() => {
                setShowKeyModal(true);
                setCreatedKeyRaw(null);
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary text-white text-xs font-medium rounded-btn hover:bg-primary-hover"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Create API Key</span>
            </button>
          </div>

          {/* Show-Once Secret Key Banner */}
          {createdKeyRaw && (
            <div className="mb-4 p-4 bg-success-soft border border-success/30 rounded-card">
              <h4 className="text-xs font-semibold text-success mb-1 flex items-center gap-1.5">
                <ShieldCheck className="w-4 h-4" />
                <span>API Key Generated Successfully</span>
              </h4>
              <p className="text-xs text-text mb-2">
                Copy this key now. It will never be shown again and cannot be recovered if lost.
              </p>
              <div className="flex items-center gap-2 font-mono text-xs bg-surface p-2 rounded border border-border">
                <span className="text-text font-bold truncate flex-1">{createdKeyRaw}</span>
                <CopyButton text={createdKeyRaw} label="Copy" />
              </div>
            </div>
          )}

          {showKeyModal && !createdKeyRaw && (
            <div className="p-4 bg-surface-muted border border-border rounded-card mb-4 max-w-md">
              <h3 className="text-xs font-semibold text-text mb-2">New Scoped API Key</h3>
              {keyError && <div className="text-xs text-danger mb-2">{keyError}</div>}
              <div className="space-y-2">
                <div>
                  <label className="block text-[11px] font-medium text-text mb-1">Key Name</label>
                  <input
                    type="text"
                    value={keyName}
                    onChange={(e) => setKeyName(e.target.value)}
                    placeholder="GitHub Actions CI Runner"
                    className="w-full px-2.5 py-1.5 bg-surface border border-border rounded text-xs"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-medium text-text mb-1">Scopes (comma-separated)</label>
                  <input
                    type="text"
                    value={keyScopes}
                    onChange={(e) => setKeyScopes(e.target.value)}
                    placeholder="ci:run"
                    className="w-full px-2.5 py-1.5 bg-surface border border-border rounded text-xs font-mono"
                  />
                </div>
                <div className="flex justify-end gap-2 pt-2">
                  <button
                    type="button"
                    onClick={() => setShowKeyModal(false)}
                    className="px-2.5 py-1 text-xs border border-border rounded bg-surface"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    disabled={!keyName.trim() || createKeyMutation.isPending}
                    onClick={() => createKeyMutation.mutate()}
                    className="px-3 py-1 text-xs bg-primary text-white rounded font-medium hover:bg-primary-hover disabled:opacity-50"
                  >
                    {createKeyMutation.isPending ? "Generating..." : "Generate Key"}
                  </button>
                </div>
              </div>
            </div>
          )}

          <DataTable
            data={apiKeys}
            emptyMessage="No API keys generated for this project."
            columns={[
              {
                key: "name",
                header: "Key Name",
                render: (k) => <span className="font-semibold text-xs text-text">{k.name}</span>,
              },
              {
                key: "key_prefix",
                header: "Prefix",
                render: (k) => (
                  <span className="font-mono text-xs bg-surface-muted px-2 py-0.5 rounded border border-border">
                    {k.key_prefix}...
                  </span>
                ),
              },
              {
                key: "scopes",
                header: "Scopes",
                render: (k) => (
                  <div className="flex gap-1 flex-wrap">
                    {(k.scopes || []).map((s: string) => (
                      <span key={s} className="font-mono text-[10px] bg-primary-soft text-primary px-1.5 py-0.5 rounded">
                        {s}
                      </span>
                    ))}
                  </div>
                ),
              },
              {
                key: "actions",
                header: "",
                render: (k) => (
                  <button
                    onClick={() => revokeKeyMutation.mutate(k.id)}
                    className="text-text-muted hover:text-danger p-1 rounded hover:bg-surface-muted transition-colors"
                    title="Revoke key"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                ),
              },
            ]}
          />
        </div>
      </div>
    </AppShell>
  );
}
