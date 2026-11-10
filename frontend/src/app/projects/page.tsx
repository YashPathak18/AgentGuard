"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { FolderPlus, Layers } from "lucide-react";
import { apiClient } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/query-keys";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/ui/empty-state";

export default function ProjectsPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);

  const { data: projects = [], isLoading } = useQuery({
    queryKey: queryKeys.projects.all(),
    queryFn: async () => {
      const res = await apiClient.GET("/api/v1/projects");
      return (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
    },
  });

  const createMutation = useMutation({
    mutationFn: async () => {
      setError(null);
      const res = await apiClient.POST("/api/v1/projects", {
        body: { name, description },
      });
      if (res.error) {
        throw new Error((res.error as any).detail || "Failed to create project");
      }
      return res.data;
    },
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: queryKeys.projects.all() });
      setShowCreate(false);
      setName("");
      setDescription("");
      if (data?.id) {
        router.push(`/projects/${data.id}`);
      }
    },
    onError: (err: any) => {
      setError(err.message);
    },
  });

  return (
    <div className="min-h-screen bg-background p-8 max-w-[1000px] mx-auto">
      <PageHeader
        title="Projects"
        description="Select a project to access agent evaluations, policies, and security traces."
        action={
          <button
            onClick={() => setShowCreate(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary hover:bg-primary-hover text-white text-xs font-medium rounded-btn transition-colors"
          >
            <FolderPlus className="w-4 h-4" />
            <span>New Project</span>
          </button>
        }
      />

      {showCreate && (
        <div className="bg-surface border border-border rounded-card p-6 mb-6 shadow-sm">
          <h3 className="text-sm font-semibold text-text mb-3">Create New Project</h3>
          {error && <div className="text-xs text-danger mb-3">{error}</div>}
          <div className="space-y-3">
            <div>
              <label className="block text-xs font-medium text-text mb-1">Project Name</label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Enterprise Agent Security"
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-text mb-1">Description</label>
              <textarea
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Evaluation and runtime protection for production agent workflows."
                className="w-full px-3 py-2 bg-surface-muted border border-border rounded-input text-xs h-20"
              />
            </div>
            <div className="flex gap-2 justify-end pt-2">
              <button
                type="button"
                onClick={() => setShowCreate(false)}
                className="px-3 py-1.5 bg-surface border border-border rounded-btn text-xs text-text-muted hover:text-text"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={!name.trim() || createMutation.isPending}
                onClick={() => createMutation.mutate()}
                className="px-4 py-1.5 bg-primary text-white rounded-btn text-xs font-medium hover:bg-primary-hover disabled:opacity-50"
              >
                {createMutation.isPending ? "Creating..." : "Create Project"}
              </button>
            </div>
          </div>
        </div>
      )}

      {isLoading ? (
        <div className="text-xs text-text-muted">Loading projects...</div>
      ) : projects.length === 0 ? (
        <EmptyState
          title="No projects found"
          description="Create your first project to start running agent evaluations and defining security policies."
          action={
            <button
              onClick={() => setShowCreate(true)}
              className="px-3 py-1.5 bg-primary text-white text-xs font-medium rounded-btn"
            >
              Create Project
            </button>
          }
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {projects.map((proj: any) => (
            <div
              key={proj.id}
              onClick={() => router.push(`/projects/${proj.id}`)}
              className="bg-surface border border-border rounded-card p-5 hover:border-primary/50 transition-all cursor-pointer shadow-sm flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center gap-2 mb-2">
                  <Layers className="w-4 h-4 text-primary" />
                  <h3 className="text-sm font-semibold text-text">{proj.name}</h3>
                </div>
                <p className="text-xs text-text-muted line-clamp-2">
                  {proj.description || "No project description provided."}
                </p>
              </div>
              <div className="mt-4 pt-3 border-t border-border flex items-center justify-between text-[11px] text-text-muted">
                <span className="font-mono">{proj.slug}</span>
                <span>{new Date(proj.created_at).toLocaleDateString()}</span>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
