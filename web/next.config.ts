import type { NextConfig } from "next";

const config: NextConfig = {
  reactStrictMode: true,
  experimental: { typedRoutes: false },
  async rewrites() {
    const api = process.env.WATTCLAW_API ?? "http://127.0.0.1:8090";
    return [{ source: "/api/wc/:path*", destination: `${api}/:path*` }];
  },
};

export default config;
