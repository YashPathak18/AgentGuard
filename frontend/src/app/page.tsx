"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { apiClient } from "@/lib/api/client";

export default function RootPage() {
  const router = useRouter();

  useEffect(() => {
    async function checkAuth() {
      try {
        const res = await apiClient.GET("/api/v1/projects");
        const list = (res.data as any)?.items || (Array.isArray(res.data) ? res.data : []);
        if (list.length > 0) {
          router.push(`/projects/${list[0].id}`);
        } else if (res.data) {
          router.push("/projects");
        } else {
          router.push("/login");
        }
      } catch {
        router.push("/login");
      }
    }
    checkAuth();
  }, [router]);

  return (
    <div className="h-screen w-screen flex items-center justify-center bg-background text-text-muted text-xs">
      Loading AgentGuard AI...
    </div>
  );
}
