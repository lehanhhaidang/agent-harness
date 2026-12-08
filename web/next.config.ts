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
  experimental: {
    // Proxied API requests are cut after 30 s of silence by default. A blocking `/v1` request waits up to
    // API_BLOCKING_TIMEOUT_SECONDS (default 120) with no bytes, so allow more (milliseconds).
    proxyTimeout: 150_000,
  },
};

export default nextConfig;
