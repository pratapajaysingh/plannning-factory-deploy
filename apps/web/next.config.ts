import path from "node:path";
import type { NextConfig } from "next";

const config: NextConfig = {
  devIndicators: false,
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
  agentRules: false,
  experimental: { agentUpgrade: false },
  allowedDevOrigins: ["127.0.0.1"],
  // `make share` serves the app and its API through one address.
  rewrites: async () =>
    process.env.API_PROXY ? [{ source: "/api/:path*", destination: `${process.env.API_PROXY}/api/:path*` }] : [],
  turbopack: { root: path.resolve(process.cwd(), "../..") },
};

export default config;
