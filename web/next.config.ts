import type { NextConfig } from "next";

import { apiOrigin as readApiOrigin } from "./src/shared/api/api-origin";

/**
 * The browser calls the API on the same origin. In production the reverse
 * proxy routes these paths to the API; under `next dev` and `next start` these
 * rewrites do it, so cookies stay first-party. `API_ORIGIN` is read at build
 * time for `next start` and at startup for `next dev`.
 */
const apiOrigin = readApiOrigin();

const nextConfig: NextConfig = {
  reactStrictMode: true,
  async rewrites() {
    return [
      { source: "/console/api/:path*", destination: `${apiOrigin}/console/api/:path*` },
      { source: "/widget/api/:path*", destination: `${apiOrigin}/widget/api/:path*` },
      { source: "/health", destination: `${apiOrigin}/health` },
    ];
  },
};

export default nextConfig;
