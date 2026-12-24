type Settings = Record<string, unknown>;
const initialSettings = {
  wait: { seconds: 60 },
  execute_workflow: { workflow_id: "", version: 1, inputs: {} },
  stop_error: { code: "stopped", message: "" },
  respond_to_webhook: { status: 200, headers: {}, respond_with: "json", body: {} },
  no_op: {},
  switch: {
    source: { node_key: "", port: "out", path: [] },
    rules: [{ handle: "branch1", path: [], kind: "number", operator: "ge", value: 0 }],
    all_matches: false,
  },
} satisfies Record<string, Settings>;
export const controlDefaults: Record<keyof typeof initialSettings, Record<string, unknown>> &
  Record<string, Settings> = initialSettings;

export function switchHandles(settings: Settings): string[] {
  const rules = Array.isArray(settings.rules) ? settings.rules : [];
  return [
    ...new Set([
      ...rules.map((r) => r?.handle).filter((h) => typeof h === "string" && h),
      "fallback",
    ]),
  ];
}

export function controlProblems(kind: string, s: Settings): string[] {
  const bad: string[] = [];
  if (kind === "switch") {
    const source = s.source as { node_key: string; path: unknown[] } | undefined;
    if (!source?.node_key || !source.path?.length) bad.push("source");
    if (
      !Array.isArray(s.rules) ||
      !s.rules.length ||
      switchHandles(s).length !== s.rules.length + 1 ||
      s.rules.some((r) => !r?.path?.length || !/^[a-zA-Z][a-zA-Z0-9_]{0,31}$/.test(r.handle))
    )
      bad.push("rules");
  }
  if (kind === "wait") {
    if (s.until !== undefined) {
      if (
        !Number.isFinite(Date.parse(String(s.until))) ||
        !/(Z|[+-]\d\d:\d\d)$/.test(String(s.until))
      )
        bad.push("until");
    } else if (!Number.isInteger(s.seconds) || Number(s.seconds) < 0) bad.push("seconds");
  }
  if (kind === "execute_workflow") {
    if (!s.workflow_id) bad.push("workflow_id");
    if (!Number.isInteger(s.version) || Number(s.version) < 1) bad.push("version");
  }
  if (kind === "stop_error") {
    if (!s.code || !/^[a-zA-Z][a-zA-Z0-9_]{0,63}$/.test(String(s.code))) bad.push("code");
    if (!s.message) bad.push("message");
  }
  if (kind === "respond_to_webhook") bad.push(...replyProblems(s));
  return bad;
}

function replyProblems(s: Settings): string[] {
  const bad: string[] = [];
  if (!whole(s.status ?? 200, 200, 599)) bad.push("status");
  if (!Object.keys(s.headers ?? {}).every(mayAnswerWith)) bad.push("headers");
  if (!["json", "text", "empty"].includes(String(s.respond_with ?? "json")))
    bad.push("respond_with");
  if (s.respond_with === "text" && s.body != null && typeof s.body !== "string") bad.push("body");
  return bad;
}

function whole(value: unknown, low: number, high: number): boolean {
  return Number.isInteger(value) && Number(value) >= low && Number(value) <= high;
}

/** Problems of how Start answers a webhook call. */
export function webhookProblems(s: Settings): string[] {
  const bad: string[] = [];
  if (!["accepted", "wait"].includes(String(s.response ?? "accepted"))) bad.push("response");
  if (!whole(s.response_seconds ?? 30, 1, 120)) bad.push("response_seconds");
  return bad;
}

/** Headers of a webhook's answer that act on the Admin UI's origin or on the connection; the API has the same list. */
const REFUSED_HEADERS = new Set(
  (
    "set-cookie set-cookie2 location refresh clear-site-data strict-transport-security public-key-pins " +
    "service-worker-allowed x-content-type-options sourcemap alt-svc date server connection keep-alive " +
    "proxy-connection transfer-encoding trailer upgrade te"
  ).split(" "),
);

function mayAnswerWith(header: string): boolean {
  const name = header.toLowerCase();
  return (
    /^[a-z0-9!#$%&'*+.^_`|~-]+$/.test(name) &&
    !REFUSED_HEADERS.has(name) &&
    !name.startsWith("content-")
  );
}
