import type { Metadata } from "next";
import Sidebar from "@/components/Sidebar";
import ThemeBoot from "@/components/ThemeBoot";
import "./globals.css";

export const metadata: Metadata = {
  title: "WattClaw — AI Coding FinOps",
  description: "Cut AI coding token waste without cutting code quality.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <ThemeBoot />
        <div className="grid min-h-screen" style={{ gridTemplateColumns: "240px 1fr" }}>
          <Sidebar />
          <main className="px-8 py-6 max-w-[1280px]">{children}</main>
        </div>
      </body>
    </html>
  );
}
