"use client";
import { useEffect } from "react";

/** Tiny client-only effect that applies the persisted theme before hydration. */
export default function ThemeBoot() {
  useEffect(() => {
    const t = localStorage.getItem("wattclaw-theme") || "light";
    document.documentElement.setAttribute("data-theme", t);
  }, []);
  return null;
}
