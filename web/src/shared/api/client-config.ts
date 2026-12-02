import { createAuthFetch } from "./auth-fetch";
import type { CreateClientConfig } from "./generated/client.gen";

/**
 * The browser reaches the API on the same origin (behind the reverse proxy),
 * so the base URL stays empty and cookies flow with every request.
 */
const API_BASE_URL = "";

/** Admin session refresh endpoint (rotates the refresh token and the CSRF cookie). */
export const REFRESH_PATH = "/console/api/refresh";

const authFetch = createAuthFetch({
  refreshUrl: `${API_BASE_URL}${REFRESH_PATH}`,
});

/** Runtime configuration injected into the generated client (`runtimeConfigPath`). */
export const createClientConfig: CreateClientConfig = (config) => ({
  ...config,
  baseUrl: API_BASE_URL,
  credentials: "include",
  fetch: authFetch,
});
