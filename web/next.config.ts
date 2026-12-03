import type { NextConfig } from "next";

/**
 * The API paths are forwarded by `src/proxy.ts` at request time, not by
 * `rewrites()` here: rewrites are fixed at build time, and the published image
 * must read `API_ORIGIN` when it starts.
 */
const nextConfig: NextConfig = {
  reactStrictMode: true,
  // A self-contained server for the Docker image (`node server.js`).
  output: "standalone",
};

export default nextConfig;
