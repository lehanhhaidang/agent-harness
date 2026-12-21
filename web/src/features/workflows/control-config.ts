type Settings = Record<string, unknown>;
const initialSettings = {
  wait: { seconds: 60 },
  execute_workflow: { workflow_id: "", version: 1, inputs: {} },
  stop_error: { code: "stopped", message: "" },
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
  return bad;
}
