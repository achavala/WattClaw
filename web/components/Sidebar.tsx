"use client";
import clsx from "clsx";
import {
  Activity, BarChart3, FileBadge, Network, ShieldAlert, Sparkles,
  Sun, Moon,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

const NAV = [
  { href: "/overview",    label: "Overview",         Icon: Activity },
  { href: "/powerbill",   label: "Power Bill",       Icon: BarChart3 },
  { href: "/waste",       label: "Waste",            Icon: ShieldAlert },
  { href: "/attribution", label: "Cost Attribution", Icon: Network },
  { href: "/quality",     label: "Quality Trend",    Icon: Sparkles },
  { href: "/evidence",    label: "Evidence Packets", Icon: FileBadge },
];

export default function Sidebar() {
  const path = usePathname() ?? "/overview";
  const [theme, setTheme] = useState<"light" | "dark">("light");

  useEffect(() => {
    const t = (localStorage.getItem("wattclaw-theme") as "light" | "dark") || "light";
    setTheme(t);
    document.documentElement.setAttribute("data-theme", t);
  }, []);

  function toggle() {
    const next = theme === "dark" ? "light" : "dark";
    setTheme(next);
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("wattclaw-theme", next);
  }

  return (
    <aside className="sticky top-0 h-screen flex flex-col"
           style={{ background: "#0a1426", color: "#cdd5e6",
                    borderRight: "1px solid #1a2540" }}>
      <div className="px-5 pt-5 pb-3 border-b" style={{ borderColor: "#1a2540" }}>
        <h1 className="text-base font-bold tracking-tight text-white">WattClaw</h1>
        <div className="mt-0.5 text-[10px] uppercase tracking-wider"
             style={{ color: "#5b6e93" }}>
          AI Coding FinOps
        </div>
      </div>
      <nav className="mt-2 flex-1">
        {NAV.map(({ href, label, Icon }) => {
          const active = path === href || (path === "/" && href === "/overview");
          return (
            <Link key={href} href={href}
                  className={clsx(
                    "flex items-center gap-2.5 px-5 py-2 text-sm border-l-[3px] transition-colors",
                    active
                      ? "border-emerald-400 text-white bg-white/5"
                      : "border-transparent text-slate-400 hover:bg-white/5 hover:text-slate-100",
                  )}>
              <Icon size={16} className="opacity-70" />
              <span>{label}</span>
            </Link>
          );
        })}
      </nav>
      <button onClick={toggle}
              className="mx-5 mt-3 flex items-center justify-between rounded-md px-3 py-2 text-xs"
              style={{ background: "rgba(255,255,255,.04)",
                        border: "1px solid #1a2540", color: "#cdd5e6" }}>
        <span>{theme === "dark" ? "Light" : "Dark"} theme</span>
        {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
      </button>
      <div className="px-5 py-4 mt-3 border-t text-[11px]"
           style={{ borderColor: "#1a2540", color: "#5b6e93" }}>
        v0.8.0 · Next.js · live API
      </div>
    </aside>
  );
}
