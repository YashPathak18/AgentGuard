import type { Metadata } from "next";
import "./globals.css";
import { Providers } from "@/components/providers";

export const metadata: Metadata = {
  title: "AgentGuard AI — Agent Evaluation & Security Gateway",
  description: "Enterprise evaluation forge and runtime tool-call security gateway for AI agents.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-background text-text antialiased selection:bg-primary-soft selection:text-primary">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
