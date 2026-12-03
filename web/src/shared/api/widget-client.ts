import { type ClientOptions, createClient, createConfig } from "./generated/client";

/**
 * Client for the widget's end-user API. Unlike the default client it has no
 * cookies, CSRF header, or admin session refresh: each call passes the
 * widget's bearer token as `auth`.
 */
export const widgetClient = createClient(createConfig<ClientOptions>({ baseUrl: "" }));
