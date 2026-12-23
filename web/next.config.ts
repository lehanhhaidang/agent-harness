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
    // `blocking_timeout_seconds` (at most 140) with no bytes, so allow more (milliseconds).
    proxyTimeout: 150_000,
    // Next.js defaults to 10 MB, which silently truncates larger document uploads before they reach the API.
    // The largest ceiling the API accepts (`MAX_FILE_MB`, 100 MB) with headroom for multipart form overhead.
    proxyClientMaxBodySize: "105mb",
  },
  // Apps were renamed to agents (spec P4-04): old bookmarks and links keep working.
  async redirects() {
    return [
      { source: "/apps", destination: "/agents", permanent: true },
      { source: "/apps/:path*", destination: "/agents/:path*", permanent: true },
      { source: "/tools/apps", destination: "/tools/agents", permanent: true },
      // Workspace settings moved behind one page (spec P6-10).
      { source: "/providers", destination: "/settings/providers", permanent: true },
      { source: "/members", destination: "/settings/members", permanent: true },
      { source: "/tools/sandbox", destination: "/settings/sandbox", permanent: true },
      { source: "/agents/:appId/roles", destination: "/agents/:appId/prompt", permanent: true },
      {
        source: "/agents/:appId/roles/:path*",
        destination: "/agents/:appId/prompt",
        permanent: true,
      },
    ];
  },
};

export default nextConfig;
