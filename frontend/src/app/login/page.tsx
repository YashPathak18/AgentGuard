"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { apiClient, setAccessToken } from "@/lib/api/client";

export default function LoginPage() {
  const router = useRouter();
  const [isRegister, setIsRegister] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);

    try {
      if (isRegister) {
        const regRes = await apiClient.POST("/api/v1/auth/register", {
          body: {
            email,
            password,
            full_name: fullName,
          },
        });

        if (regRes.error) {
          setError((regRes.error as any).detail || "Registration failed");
          setLoading(false);
          return;
        }
      }

      // Login
      const loginRes = await apiClient.POST("/api/v1/auth/login", {
        body: {
          email,
          password,
        },
      });

      if (loginRes.error) {
        setError((loginRes.error as any).detail || "Authentication failed");
        setLoading(false);
        return;
      }

      if (loginRes.data?.access_token) {
        setAccessToken(loginRes.data.access_token);
        // Query projects to redirect to the first project or projects list
        const projRes = await apiClient.GET("/api/v1/projects");
        const projectsList = (projRes.data as any)?.items || (Array.isArray(projRes.data) ? projRes.data : []);
        if (projectsList.length > 0) {
          router.push(`/projects/${projectsList[0].id}`);
        } else {
          router.push("/projects");
        }
      }
    } catch (err: any) {
      setError(err.message || "An unexpected error occurred");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen w-screen flex items-center justify-center p-4 bg-background">
      <div className="w-full max-w-[840px] bg-surface rounded-card border border-border shadow-sm flex flex-col md:flex-row overflow-hidden min-h-[480px]">
        {/* Left Panel: Primary Soft */}
        <div className="md:w-1/2 bg-primary-soft p-8 flex flex-col justify-between border-b md:border-b-0 md:border-r border-border">
          <div>
            <div className="flex items-center gap-2 mb-6">
              <div className="w-7 h-7 rounded bg-primary flex items-center justify-center text-white font-bold text-xs">
                AG
              </div>
              <span className="font-semibold text-base text-primary">AgentGuard AI</span>
            </div>
            <h2 className="text-xl font-semibold text-text tracking-tight mb-2">
              Autonomous Agent Evaluation & Security Gateway
            </h2>
            <p className="text-xs text-text-muted leading-relaxed mb-6">
              A comprehensive platform for rigorous agent benchmarking, continuous integration gates, and runtime tool-call policy enforcement.
            </p>

            <ul className="space-y-3 text-xs text-text">
              <li className="flex items-center gap-2">
                <span className="w-1.5 h-1.5 rounded-full bg-primary" />
                <span>Deterministic pass^k and ASR metrics</span>
              </li>
              <li className="flex items-center gap-2">
                <span className="w-1.5 h-1.5 rounded-full bg-primary" />
                <span>Runtime SSRF and exfiltration defenses</span>
              </li>
              <li className="flex items-center gap-2">
                <span className="w-1.5 h-1.5 rounded-full bg-primary" />
                <span>Continuous evaluation CI gates</span>
              </li>
            </ul>
          </div>

          <div className="text-[11px] text-text-muted mt-8">
            AgentGuard AI Platform &copy; 2026
          </div>
        </div>

        {/* Right Panel: White Form */}
        <div className="md:w-1/2 p-8 flex flex-col justify-center bg-surface">
          <div className="mb-6">
            <h3 className="text-lg font-semibold text-text">
              {isRegister ? "Create Administrator Account" : "Sign In to Workspace"}
            </h3>
            <p className="text-xs text-text-muted mt-1">
              {isRegister
                ? "First registered user becomes platform system administrator"
                : "Enter your registered credentials to access projects"}
            </p>
          </div>

          {error && (
            <div className="mb-4 p-3 bg-danger-soft border border-danger/20 text-danger text-xs rounded">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            {isRegister && (
              <div>
                <label className="block text-xs font-medium text-text mb-1">Full Name</label>
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Lead Engineer"
                  className="w-full px-3 py-2 bg-surface border border-border rounded-input text-xs text-text focus:outline-none focus:border-primary"
                />
              </div>
            )}

            <div>
              <label className="block text-xs font-medium text-text mb-1">Email Address</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="developer@company.com"
                className="w-full px-3 py-2 bg-surface border border-border rounded-input text-xs text-text focus:outline-none focus:border-primary"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-text mb-1">Password</label>
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••••••"
                className="w-full px-3 py-2 bg-surface border border-border rounded-input text-xs text-text focus:outline-none focus:border-primary"
              />
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 bg-primary hover:bg-primary-hover text-white rounded-btn text-xs font-medium transition-colors disabled:opacity-50 mt-2"
            >
              {loading ? "Processing..." : isRegister ? "Complete Registration" : "Sign In"}
            </button>
          </form>

          <div className="mt-6 text-center">
            <button
              type="button"
              onClick={() => {
                setIsRegister(!isRegister);
                setError(null);
              }}
              className="text-xs text-primary hover:underline font-medium"
            >
              {isRegister ? "Already have an account? Sign in" : "Need to register first-run admin? Register"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
