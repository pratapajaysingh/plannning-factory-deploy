
import path from "node:path";
import type { NextConfig } from "next";

// Keep the Strict owner cookie first-party when Vercel and Render are on different sites.
const proxy = process.env.API_PROXY || (process.env.VERCEL === "1" && process.env.NEXT_PUBLIC_API_BASE_URL);

const config: NextConfig = {
  devIndicators: false,
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
  agentRules: false,
  experimental: { agentUpgrade: false },
  allowedDevOrigins: ["127.0.0.1"],
  env: proxy ? { NEXT_PUBLIC_API_BASE_URL: "" } : {},
  rewrites: async () => (proxy ? [{ source: "/api/:path*", destination: `${proxy}/api/:path*` }] : []),
  turbopack: { root: path.resolve(process.cwd(), "../..") },
};

export default config;
