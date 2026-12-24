import { TRANSFORM_DEFAULTS, transformProblems, structuredPaths } from "./transform-config";
import { resourceDefaults, resourceProblems } from "./resource-config";
import { controlDefaults, controlProblems, webhookProblems } from "./control-config";
import { serviceDefaults, serviceProblems } from "./service-config";
/**
 * What blocks publishing a workflow, found in the browser as the admin edits (spec P4-06, item 4).
 *
 * The same rules as the API's `domain/workflows` checks, so problems show and clear at once instead of after a
 * save. The API still checks again on publish and stays the authority; it alone checks cron expressions and
 * whether agents, tools, and knowledge bases exist. Both sides run the cases in
 * `api/tests/fixtures/workflow_checks.json`, so they cannot drift apart unnoticed.
 */
import {
  familyMap,
  inputsOf,
  isContainer,
  CAN_FAIL,
  canFail,
  fitsInside,
  loopNames,
  upstreamOf,
  type Graph,
  type GraphNode,
  handlesOf,
  type NodeKind,
} from "./graph";

export type Problem = { code: string; node: string | null; setting: string | null };

type Settings = Record<string, unknown>;
type Found = string | [setting: string, code: string];

const REFERENCE = /\{\{\s*([A-Za-z][A-Za-z0-9_]*)((?:\.[A-Za-z0-9_]+)*)\s*\}\}/g;
const WHOLE_REFERENCE = /^\{\{\s*[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*\s*\}\}$/;
const NAME = /^[A-Za-z][A-Za-z0-9_]{0,63}$/;
const FIELD_NAME = /^[A-Za-z0-9_]{1,64}$/;
const STEP_TYPES: readonly NodeKind[] = ["agent", "llm", "tool"];
const TOOL_MODES = ["allow", "approval"];
export const OPERATORS = [
  "equals",
  "not_equals",
  "contains",
  "not_contains",
  "greater_than",
  "less_than",
  "is_empty",
  "is_not_empty",
] as const;
const UNARY = ["is_empty", "is_not_empty"];
const ASK_KINDS = ["approval", "confirm", "choose", "form"];
/** What the public form shows above its fields, and how long each may be. */
const FORM_TEXT = { title: 200, description: 2000 };
const FIELD_TYPES = ["string", "number", "integer", "boolean", "array"];
export const LIMITS = {
  buttonRows: 5,
  buttonsInRow: 5,
  retries: 3,
  topK: 20,
  rules: 20,
  outputs: 20,
  arguments: 30,
  text: 20_000,
  waitHours: 720,
  loopRounds: 100,
  loopWaitSeconds: 3600,
  fields: 10,
  fieldText: 200,
  options: [2, 10],
  optionId: 64,
  optionLabel: 100,
} as const;

/** Every problem of `graph`: how its steps connect, then each step's settings and variables. */
export function checkGraph(graph: Graph): Problem[] {
  return [
    ...structureProblems(graph),
    ...graph.nodes.flatMap((node) => nodeProblems(graph, node)),
    ...chatProblems(graph),
  ];
}

/** What would leave the person who wrote without an answer, or the run without its inputs. */
function chatProblems(graph: Graph): Problem[] {
  const start = graph.nodes.find((node) => node.type === "start");
  if (!start || (start.settings.chat ?? null) === null) return [];
  const answers = graph.nodes.some(
    ({ type, settings, disabled }) =>
      !disabled &&
      (type === "reply" ||
        (type === "end" && Array.isArray(settings.outputs) && settings.outputs.length > 0)),
  );
  const inputs = start.settings.inputs;
  const required = isObject(inputs) && Array.isArray(inputs.required) && inputs.required.length > 0;
  return [
    ...(answers ? [] : [problem("chat_never_answers", start.key, "chat")]),
    ...(required ? [problem("chat_has_no_fields", start.key, "inputs")] : []),
  ];
}

// ---------- structure ----------

function structureProblems(graph: Graph): Problem[] {
  const problems: Problem[] = [];
  const byKey = new Map(graph.nodes.map((node) => [node.key, node]));
  const starts = graph.nodes.filter((node) => node.type === "start");
  if (starts.length !== 1) problems.push(problem("one_start_needed"));
  for (const node of graph.nodes) {
    const ports = inputsOf(node);
    if (ports.length > 1)
      for (const port of ports) {
        if (graph.edges.filter((e) => e.target === node.key && e.target_port === port).length !== 1)
          problems.push(problem("pair_input_required", node.key, port));
      }
  }
  for (const node of graph.nodes) {
    if (node.disabled && !canDisable(node)) problems.push(problem("cannot_disable", node.key));
    if (node.parent && !isContainer(byKey.get(node.parent)))
      problems.push(problem("unknown_container", node.key));
    if (node.parent && !fitsInside(node.type)) problems.push(problem("container_depth", node.key));
    if (isContainer(node) && !node.disabled) problems.push(...insideProblems(graph, node));
  }
  /** The container a step really sits in. */
  const containerOf = (node: GraphNode) =>
    node.parent && isContainer(byKey.get(node.parent)) ? node.parent : null;
  const seen = new Set<string>();
  for (const edge of graph.edges) {
    const source = byKey.get(edge.source);
    const target = byKey.get(edge.target);
    if (!source || !target) {
      problems.push(problem("unknown_node", source ? edge.target : edge.source));
      continue;
    }
    if (!(handlesOf(source) as string[]).includes(edge.handle)) {
      problems.push(problem("unknown_handle", source.key, edge.handle));
    }
    if (target.type === "start" || edge.source === edge.target) {
      problems.push(problem("invalid_edge", target.key));
    }
    if (containerOf(source) !== containerOf(target))
      problems.push(problem("edge_crosses_container", target.key));
    if (target.type !== "start" && !inputsOf(target).includes(edge.target_port ?? "in"))
      problems.push(problem("invalid_target_port", target.key, edge.target_port ?? "in"));
    const id = `${edge.target_port ?? "in"}:${edge.source}\u0000${edge.handle}\u0000${edge.target}`;
    if (seen.has(id)) problems.push(problem("duplicate_edge", source.key));
    seen.add(id);
  }
  if (hasCycle(graph)) problems.push(problem("cycle"));
  const start = starts.length === 1 ? starts[0] : undefined;
  if (start) {
    const reached = reachable(graph, start.key);
    for (const node of graph.nodes) {
      // With one entry and no cycle, every step inside a container is reached from that entry.
      if (!reached.has(node.key) && !containerOf(node))
        problems.push(problem("unreachable", node.key));
    }
  }
  return problems;
}

/** A container runs its steps from the one nothing inside leads to. */
function insideProblems(graph: Graph, container: GraphNode): Problem[] {
  const inside = new Set(
    graph.nodes.filter((node) => node.parent === container.key).map((node) => node.key),
  );
  if (!inside.size) return [problem("container_empty", container.key)];
  const led = new Set(
    graph.edges
      .filter((edge) => inside.has(edge.source) && inside.has(edge.target))
      .map((edge) => edge.target),
  );
  return inside.size - led.size === 1 ? [] : [problem("container_entry", container.key)];
}

/** Only a step with one way in and one way out can pass its input on instead of running. */
export function canDisable(node: GraphNode): boolean {
  const ways = (handlesOf(node) as string[]).filter((handle) => handle !== "error");
  return inputsOf(node).length === 1 && ways.length === 1 && ways[0] === "out";
}

function known(graph: Graph) {
  const keys = new Set(graph.nodes.map((node) => node.key));
  return graph.edges.filter((edge) => keys.has(edge.source) && keys.has(edge.target));
}

function reachable(graph: Graph, from: string): Set<string> {
  const edges = known(graph);
  const seen = new Set([from]);
  const queue = [from];
  while (queue.length) {
    const key = queue.shift();
    for (const edge of edges) {
      if (edge.source === key && !seen.has(edge.target)) {
        seen.add(edge.target);
        queue.push(edge.target);
      }
    }
  }
  return seen;
}

function hasCycle(graph: Graph): boolean {
  const edges = known(graph);
  const waiting = new Map(graph.nodes.map((node) => [node.key, 0]));
  for (const edge of edges) waiting.set(edge.target, (waiting.get(edge.target) ?? 0) + 1);
  const queue = [...waiting].filter(([, count]) => count === 0).map(([key]) => key);
  let done = 0;
  while (queue.length) {
    const key = queue.shift();
    done += 1;
    for (const edge of edges) {
      if (edge.source !== key) continue;
      const left = (waiting.get(edge.target) ?? 0) - 1;
      waiting.set(edge.target, left);
      if (left === 0) queue.push(edge.target);
    }
  }
  return done !== graph.nodes.length;
}

// ---------- settings ----------

function nodeProblems(graph: Graph, node: GraphNode): Problem[] {
  if (node.disabled || graph.nodes.find((item) => item.key === node.parent)?.disabled) return [];
  if (node.definition?.form === "rules") {
    const result: Problem[] = [];
    const { source, rules, match } = node.settings;
    const before = upstreamOf(graph, node.key);
    const origin = isObject(source) && graph.nodes.find((n) => n.key === source.node_key);
    if (
      !isObject(source) ||
      typeof source.node_key !== "string" ||
      !before.has(source.node_key) ||
      (source.port !== "out" &&
        !graph.nodes.some(
          (n) => n.key === source.node_key && handlesOf(n).includes(String(source.port)),
        )) ||
      !Array.isArray(source.path) ||
      !source.path.length ||
      !origin ||
      !fieldsOf(graph, origin).includes(String(source.path[0]))
    ) {
      const code = origin && origin.disabled ? "disabled_reference" : "unknown_variable";
      result.push(problem(code, node.key, "source"));
    }
    if (
      !Array.isArray(rules) ||
      !rules.length ||
      rules.some((r) => !validRule(r, node.definition!.operators))
    )
      result.push(problem("setting_invalid", node.key, "rules"));
    if (match !== "all" && match !== "any")
      result.push(problem("setting_invalid", node.key, "match"));
    return result;
  }
  const service = node.definition?.service;
  const own = isContainer(node)
    ? containerProblems(node)
    : [
        ...settingsProblems(node.type, node.settings),
        ...(service ? serviceProblems(service, node.settings) : []),
      ];
  const found = own.map((item) =>
    typeof item === "string"
      ? problem("setting_invalid", node.key, item)
      : problem(item[1], node.key, item[0]),
  );
  if (node.type === "respond_to_webhook" && !graph.nodes.some(waitsForAnswer))
    found.push(problem("needs_waiting_webhook", node.key));
  return [...found, ...variableProblems(graph, node)];
}

function waitsForAnswer({ type, settings }: GraphNode): boolean {
  return type === "start" && Boolean(settings.webhook) && settings.response === "wait";
}

export function settingsProblems(kind: NodeKind, settings: Settings): Found[] {
  const found = [...CHECKS[kind](settings)];
  if (kind in CAN_FAIL) found.push(...failureProblems(settings));
  return [...found, ...lengthProblems(settings)];
}

function containerProblems({ type, settings }: GraphNode): Found[] {
  return [
    ...(type === "loop" ? roundProblems(settings) : itemProblems(settings)),
    ...failureProblems(settings),
    ...lengthProblems(settings),
  ];
}

function lengthProblems(settings: Settings): Found[] {
  if (textsIn(settings).some((text) => text.length > LIMITS.text))
    return [["settings", "text_too_long"]];
  return [];
}

function isEmpty(value: unknown): boolean {
  if (value === null || value === undefined) return true;
  if (typeof value === "string" || Array.isArray(value)) return value.length === 0;
  if (typeof value === "object") return Object.keys(value).length === 0;
  return false;
}

function missing(settings: Settings, ...names: string[]): Found[] {
  return names.filter((name) => isEmpty(settings[name])).map((name) => [name, "setting_required"]);
}

function isInt(value: unknown, low: number, high: number): boolean {
  return typeof value === "number" && Number.isInteger(value) && value >= low && value <= high;
}

function isObject(value: unknown): value is Settings {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function or<T>(value: unknown, fallback: T): unknown {
  return value === undefined ? fallback : value;
}

function modelProblems(settings: Settings): Found[] {
  const model = settings.model;
  return isObject(model) && model.provider && model.model ? [] : [["model", "setting_required"]];
}

function failureProblems(settings: Settings): Found[] {
  const found: Found[] = [];
  if (!isInt(or(settings.retry, 0), 0, LIMITS.retries)) found.push("retry");
  if (!["stop", "branch"].includes(String(or(settings.on_error, "stop")))) found.push("on_error");
  return found;
}

function isZone(name: unknown): boolean {
  if (typeof name !== "string" || !name) return false;
  try {
    new Intl.DateTimeFormat("en", { timeZone: name });
    return true;
  } catch {
    return false;
  }
}

/** The subset of form schemas the API accepts for Start inputs and Ask forms. */
function formOk(schema: unknown): boolean {
  if (!isObject(schema) || schema.type !== "object" || !isObject(schema.properties)) return false;
  const allowed = new Set(["type", "properties", "required", "title", "description"]);
  if (Object.keys(schema).some((key) => !allowed.has(key))) return false;
  const properties = schema.properties;
  const fields = Object.entries(properties);
  if (fields.length < 1 || fields.length > LIMITS.fields) return false;
  const required = or(schema.required, []);
  if (!Array.isArray(required) || required.some((name) => !(String(name) in properties)))
    return false;
  return fields.every(
    ([name, field]) =>
      FIELD_NAME.test(name) &&
      isObject(field) &&
      FIELD_TYPES.includes(String(field.type)) &&
      ["title", "description"].every(
        (key) =>
          !(key in field) ||
          (typeof field[key] === "string" && field[key].length <= LIMITS.fieldText),
      ),
  );
}

/** The public form shows `inputs`, so it needs at least one. */
function formProblems({ form, inputs }: Settings): Found[] {
  if (form === undefined || form === null) return [];
  const ok =
    isObject(form) &&
    Object.entries(FORM_TEXT).every(([name, length]) => {
      const text = or(form[name], "");
      return typeof text === "string" && text.length <= length;
    });
  const asks = isObject(inputs) && Object.keys(inputs).length > 0;
  return [...(ok ? [] : ["form"]), ...(asks ? [] : [["inputs", "form_needs_fields"] as Found])];
}

const CHAT_SETTINGS = ["history", "on_busy", "queue_limit", "failed_text"];

function chatOk(chat: unknown): boolean {
  if (!isObject(chat)) return false;
  const within = (value: unknown, least: number, most: number) =>
    value === undefined ||
    (Number.isInteger(value) && Number(value) >= least && Number(value) <= most);
  const text = chat.failed_text === undefined ? "" : chat.failed_text;
  return (
    Object.keys(chat).every((name) => CHAT_SETTINGS.includes(name)) &&
    within(chat.history, 0, 50) &&
    within(chat.queue_limit, 1, 100) &&
    ["queue", "parallel", "skip"].includes(
      String(chat.on_busy === undefined ? "queue" : chat.on_busy),
    ) &&
    typeof text === "string" &&
    text.length <= 2000
  );
}

const ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

/** The address of a stream of events holds no secret: that is what a credential is for. */
function streamOk(sse: unknown): boolean {
  if (!isObject(sse) || typeof sse.url !== "string" || sse.url.length > 2000) return false;
  if (!Object.keys(sse).every((name) => ["url", "credential_id"].includes(name))) return false;
  const credential = sse.credential_id ?? null;
  if (credential !== null && !ID.test(String(credential))) return false;
  if (!/^https?:\/\//i.test(sse.url.trim())) return false;
  try {
    const url = new URL(sse.url.trim());
    return Boolean(url.hostname) && !url.username && !url.password;
  } catch {
    return false;
  }
}

function startProblems(settings: Settings): Found[] {
  const found: Found[] = [];
  if (settings.inputs !== undefined && settings.inputs !== null && !formOk(settings.inputs))
    found.push("inputs");
  if (typeof or(settings.webhook, false) !== "boolean") found.push("webhook");
  found.push(...webhookProblems(settings));
  if ((settings.sse ?? null) !== null && !streamOk(settings.sse)) found.push("sse");
  if ((settings.chat ?? null) !== null && !chatOk(settings.chat)) found.push("chat");
  found.push(...formProblems(settings));
  const schedule = settings.schedule;
  if (schedule === undefined || schedule === null) return found;
  if (!isObject(schedule) || typeof schedule.cron !== "string" || !schedule.cron.trim()) {
    return [...found, ["schedule", "setting_required"]];
  }
  if (!isZone(or(schedule.timezone, "UTC"))) found.push(["schedule", "invalid_timezone"]);
  if (
    !["once", "skip"].includes(String(or(schedule.missed, "once"))) ||
    typeof or(schedule.skip_if_running, true) !== "boolean"
  ) {
    found.push("schedule");
  }
  return found;
}

function agentProblems(settings: Settings): Found[] {
  const found = missing(settings, "message");
  if (settings.mode === "use") return [...found, ...missing(settings, "agent_id")];
  if (settings.mode !== "define") return [...found, ["mode", "setting_required"]];
  found.push(
    ...modelProblems(settings),
    ...missing(settings, "instructions"),
    ...toolsProblems(or(settings.tools, [])),
  );
  if (!Array.isArray(or(settings.knowledge_base_ids, []))) found.push("knowledge_base_ids");
  return found;
}

function toolsProblems(tools: unknown): Found[] {
  if (!Array.isArray(tools)) return ["tools"];
  const names = tools.filter(isObject).map((tool) => tool.name);
  const valid = tools.every(
    (tool) => isObject(tool) && TOOL_MODES.includes(String(or(tool.mode, "allow"))),
  );
  const ok =
    names.length === tools.length &&
    new Set(names).size === names.length &&
    names.every(Boolean) &&
    valid;
  return ok ? [] : ["tools"];
}

function llmProblems(settings: Settings): Found[] {
  const found = [...modelProblems(settings), ...missing(settings, "message")];
  if (typeof or(settings.json, false) !== "boolean") found.push("json");
  return found;
}

function toolProblems(settings: Settings): Found[] {
  const found = missing(settings, "tool");
  const args = or(settings.arguments, {});
  if (!isObject(args) || Object.keys(args).length > LIMITS.arguments) found.push("arguments");
  if (!TOOL_MODES.includes(String(or(settings.mode, "allow")))) found.push("mode");
  return found;
}

const RETRIEVAL_METHODS = new Set(["hybrid", "vector", "full_text"]);
const FUSION_MODES = new Set(["rrf", "weighted"]);

function isUnitNumber(value: unknown): boolean {
  return typeof value === "number" && !Number.isNaN(value) && value >= 0 && value <= 1;
}

function knowledgeProblems(settings: Settings): Found[] {
  const found = missing(settings, "knowledge_base_ids", "query");
  if (!isInt(or(settings.top_k, 5), 1, LIMITS.topK)) found.push("top_k");
  if (!RETRIEVAL_METHODS.has(String(or(settings.method, "hybrid")))) found.push("method");
  if (!FUSION_MODES.has(String(or(settings.fusion_mode, "rrf")))) found.push("fusion_mode");
  if (!isUnitNumber(or(settings.vector_weight, 0.7))) found.push("vector_weight");
  if (
    settings.score_threshold !== undefined &&
    settings.score_threshold !== null &&
    !isUnitNumber(settings.score_threshold)
  ) {
    found.push("score_threshold");
  }
  const rerankEnabled = or(settings.rerank_enabled, false);
  if (typeof rerankEnabled !== "boolean") {
    found.push("rerank_enabled");
  } else if (rerankEnabled) {
    if (typeof settings.rerank_provider !== "string" || !settings.rerank_provider.trim()) {
      found.push("rerank_provider");
    }
    if (typeof settings.rerank_model !== "string" || !settings.rerank_model.trim()) {
      found.push("rerank_model");
    }
  }
  return found;
}

function ruleOk(rule: unknown): boolean {
  if (!isObject(rule) || !(OPERATORS as readonly string[]).includes(String(rule.operator))) {
    return false;
  }
  if (typeof rule.left !== "string" || !rule.left) return false;
  return UNARY.includes(String(rule.operator)) || typeof rule.right === "string";
}

function conditionProblems(settings: Settings): Found[] {
  const found: Found[] = [];
  if (!["all", "any"].includes(String(or(settings.match, "all")))) found.push("match");
  const rules = settings.rules;
  if (!Array.isArray(rules) || rules.length === 0) return [...found, ["rules", "setting_required"]];
  if (rules.length > LIMITS.rules || !rules.every(ruleOk)) found.push("rules");
  return found;
}

function forEachProblems(settings: Settings): Found[] {
  return [...itemProblems(settings), ...stepProblems(settings)];
}

function itemProblems(settings: Settings): Found[] {
  const found: Found[] = [];
  const listed = settings.list;
  if (typeof listed !== "string" || !WHOLE_REFERENCE.test(listed.trim()))
    found.push(["list", "variable_required"]);
  if (!["stop", "skip"].includes(String(or(settings.on_failure, "stop")))) found.push("on_failure");
  if (typeof or(settings.output, "") !== "string") found.push("output");
  return found;
}

function loopProblems(settings: Settings): Found[] {
  return [...stepProblems(settings), ...roundProblems(settings)];
}

function roundProblems(settings: Settings): Found[] {
  const found: Found[] = [];
  const until = settings.until;
  if (!isObject(until)) found.push(["until", "setting_required"]);
  else
    for (const item of conditionProblems(until))
      found.push(typeof item === "string" ? "until" : ["until", item[1]]);
  if (!isInt(or(settings.wait_seconds, 30), 0, LIMITS.loopWaitSeconds)) found.push("wait_seconds");
  if (!isInt(or(settings.max_rounds, 10), 1, LIMITS.loopRounds)) found.push("max_rounds");
  if (!["fail", "continue"].includes(String(or(settings.on_limit, "fail")))) found.push("on_limit");
  return found;
}

function stepProblems(settings: Settings): Found[] {
  const found: Found[] = [];
  const step = settings.step;
  const kind = isObject(step) ? step.type : undefined;
  if (!isObject(step) || !STEP_TYPES.includes(kind as NodeKind))
    return [...found, ["step", "setting_required"]];
  const inner = or(step.settings, {});
  if (!isObject(inner)) return [...found, "step"];
  for (const item of settingsProblems(kind as NodeKind, inner)) {
    found.push(
      typeof item === "string" ? [`step.${item}`, "setting_invalid"] : [`step.${item[0]}`, item[1]],
    );
  }
  return found;
}

function optionsOk(options: unknown): boolean {
  if (!Array.isArray(options) || !options.every(isObject)) return false;
  const [low, high] = LIMITS.options;
  if (options.length < low || options.length > high) return false;
  const ids = options.map((option) => String(or(option.id, "")));
  if (new Set(ids).size !== ids.length) return false;
  return options.every((option) => {
    const id = String(or(option.id, ""));
    const label = String(or(option.label, "")).trim();
    return (
      id.length >= 1 &&
      id.length <= LIMITS.optionId &&
      label.length >= 1 &&
      label.length <= LIMITS.optionLabel
    );
  });
}

function askProblems(settings: Settings): Found[] {
  const found: Found[] = [];
  const kind = settings.kind;
  if (!ASK_KINDS.includes(String(kind))) found.push(["kind", "setting_required"]);
  found.push(...missing(settings, "message"));
  if (!isInt(or(settings.wait_hours, 24), 1, LIMITS.waitHours)) found.push("wait_hours");
  if (kind === "choose" && !optionsOk(settings.options ?? [])) found.push("options");
  if (kind === "form" && !formOk(settings.fields ?? {})) found.push("fields");
  return found;
}

function templateProblems(settings: Settings): Found[] {
  return missing(settings, "text");
}

const SEND_FORMATS = ["markdown", "plain"];
const SEND_FILE_AS = ["document", "photo"];
const SEND_OPERATIONS = ["send", "edit"];

function sendProblems(settings: Settings): Found[] {
  const found: Found[] = missing(settings, "connection_id", "chat", "message");
  found.push(...messageProblems(settings));
  if (typeof or(settings.mention_everyone, false) !== "boolean") found.push("mention_everyone");
  if (!SEND_OPERATIONS.includes(String(or(settings.operation, "send")))) found.push("operation");
  if (settings.operation === "edit") found.push(...missing(settings, "message_id"));
  return found;
}

function replyProblems(settings: Settings): Found[] {
  const found: Found[] = [...missing(settings, "message"), ...messageProblems(settings)];
  if (typeof or(settings.wait, false) !== "boolean") found.push("wait");
  const minutes = or(settings.wait_minutes, 60);
  if (!Number.isInteger(minutes) || Number(minutes) < 1 || Number(minutes) > 43_200)
    found.push("wait_minutes");
  return found;
}

/** How a message to a chat app looks. */
function messageProblems(settings: Settings): Found[] {
  const found: Found[] = [];
  if (!SEND_FORMATS.includes(String(or(settings.format, "markdown")))) found.push("format");
  if (typeof or(settings.file, "") !== "string") found.push("file");
  for (const flag of ["caption", "silent"]) {
    if (typeof or(settings[flag], false) !== "boolean") found.push(flag);
  }
  if (!SEND_FILE_AS.includes(String(or(settings.file_as, "document")))) found.push("file_as");
  if (!buttonsOk(or(settings.buttons, []))) found.push("buttons");
  return found;
}

/** A button opens an address or gives a value back, not both. */
function doesOneThing(button: Settings): boolean {
  const does = [button.url, button.value].filter((value) => (value ?? "") !== "");
  return does.length === 1 && typeof does[0] === "string" && does[0].trim() !== "";
}

function buttonsOk(rows: unknown): boolean {
  const filled = (value: unknown) => typeof value === "string" && value.trim() !== "";
  return (
    Array.isArray(rows) &&
    rows.length <= LIMITS.buttonRows &&
    rows.every(
      (row) =>
        Array.isArray(row) &&
        row.length > 0 &&
        row.length <= LIMITS.buttonsInRow &&
        row.every((button) => isObject(button) && filled(button.text) && doesOneThing(button)),
    )
  );
}

function endProblems(settings: Settings): Found[] {
  const outputs = or(settings.outputs, []);
  if (!Array.isArray(outputs) || outputs.length > LIMITS.outputs) return ["outputs"];
  const names = outputs
    .filter((output) => isObject(output) && typeof output.value === "string")
    .map((output) => (output as Settings).name);
  const ok =
    names.length === outputs.length &&
    new Set(names).size === names.length &&
    names.every((name) => typeof name === "string" && NAME.test(name));
  return ok ? [] : ["outputs"];
}

const CHECKS: Record<NodeKind, (settings: Settings) => Found[]> = {
  ...familyMap(TRANSFORM_DEFAULTS, (kind) => (s: Settings) => transformProblems(kind, s)),
  ...familyMap(resourceDefaults, (kind) => (s: Settings) => resourceProblems(kind, s)),
  ...familyMap(controlDefaults, (kind) => (s: Settings) => controlProblems(kind, s)),
  // Checked with the service the catalog describes; see `nodeProblems`.
  ...familyMap(serviceDefaults, () => () => []),
  filter: () => [],
  start: startProblems,
  agent: (s) => [...agentProblems(s), ...transformProblems("agent", s)],
  llm: (s) => [...llmProblems(s), ...transformProblems("llm", s)],
  tool: toolProblems,
  knowledge: knowledgeProblems,
  condition: conditionProblems,
  for_each: forEachProblems,
  loop: loopProblems,
  ask: askProblems,
  template: templateProblems,
  send: sendProblems,
  reply: replyProblems,
  end: endProblems,
};

// ---------- variables ----------

/** Names only some settings may use: a For-each step's item, and a Loop's round and result (spec P4-10). */
const LOOP_NAMES = ["item", "index", "round", "result"];
const INNER_NAMES: Record<string, string[]> = {
  "for_each.step": ["item", "index"],
  "loop.step": ["round"],
  "for_each.output": ["item", "index"],
  "loop.until": ["round", "result"],
};
/** Settings of a container read after its steps ran, so they may name those steps. */
const AFTER_INSIDE = ["output", "until"];

function textsIn(value: unknown): string[] {
  if (typeof value === "string") return [value];
  if (Array.isArray(value)) return value.flatMap(textsIn);
  if (isObject(value)) return Object.values(value).flatMap(textsIn);
  return [];
}

function outputsOf(node: GraphNode): string[] {
  const fields = [...(node.definition?.outputs ?? [])];
  if (canFail(node) && node.settings.on_error === "branch") fields.push("error");
  if (node.type === "agent" || node.type === "llm") fields.push(...structuredPaths(node.settings));
  return fields;
}

/** What later steps can read from `source`. A disabled one offers only what every step before it offers. */
function fieldsOf(graph: Graph, source: GraphNode): string[] {
  const seen = new Set<string>();
  const pending = [source.key];
  const given: string[][] = [];
  while (pending.length) {
    const key = pending.pop();
    const node = graph.nodes.find((item) => item.key === key);
    if (!node || seen.has(node.key)) continue;
    seen.add(node.key);
    if (node.disabled)
      pending.push(...graph.edges.filter((e) => e.target === key).map((e) => e.source));
    else given.push(outputsOf(node));
  }
  const [first = [], ...rest] = given;
  return first.filter((field) => rest.every((fields) => fields.includes(field)));
}

function variableProblems(graph: Graph, node: GraphNode): Problem[] {
  const before = upstreamOf(graph, node.key);
  const byKey = new Map(graph.nodes.map((item) => [item.key, item]));
  const given = loopNames(node.parent ? byKey.get(node.parent) : undefined);
  const inside = graph.nodes.filter((item) => item.parent === node.key).map((item) => item.key);
  const problems: Problem[] = [];
  for (const [setting, value] of Object.entries(node.settings)) {
    const after = isContainer(node) && AFTER_INSIDE.includes(setting);
    const known = after ? new Set([...before, ...inside]) : before;
    const own =
      node.settings.source &&
      (node.type in serviceDefaults ||
        (["http_request", "rss_feed_read"].includes(node.type) &&
          ["url", "headers", "body", "query"].includes(setting)))
        ? ["item", "index"]
        : after || isObject(value)
          ? (INNER_NAMES[`${node.type}.${setting}`] ?? [])
          : [];
    const inner = [...given, ...own];
    for (const text of textsIn(value)) {
      for (const match of text.matchAll(REFERENCE)) {
        const path = (match[2] ?? "").split(".").filter(Boolean);
        const code = referenceProblem(graph, byKey, known, match[1] ?? "", path, inner);
        if (code) problems.push(problem(code, node.key, setting));
      }
    }
  }
  return problems;
}

function referenceProblem(
  graph: Graph,
  byKey: Map<string, GraphNode>,
  before: Set<string>,
  name: string,
  path: string[],
  inner: string[],
): string | null {
  if (LOOP_NAMES.includes(name)) {
    const bare = name === "index" || name === "round";
    return inner.includes(name) && !(bare && path.length) ? null : "unknown_variable";
  }
  const source = byKey.get(name);
  if (!source) return "unknown_variable";
  if (!before.has(name)) return "variable_not_upstream";
  const field = path[0];
  if (!field || !fieldsOf(graph, source).includes(field))
    return source.disabled ? "disabled_reference" : "unknown_field";
  if (source.type === "start" && field === "inputs" && path.length > 1) {
    const inputs = source.settings.inputs;
    const properties = isObject(inputs) && isObject(inputs.properties) ? inputs.properties : {};
    if (!(String(path[1]) in properties)) return "unknown_field";
  }
  return null;
}

function problem(code: string, node: string | null = null, setting: string | null = null): Problem {
  return { code, node, setting };
}

export function validRule(rule: unknown, operators: Record<string, string[]>) {
  if (
    !isObject(rule) ||
    !Array.isArray(rule.path) ||
    !rule.path.length ||
    typeof rule.kind !== "string" ||
    typeof rule.operator !== "string"
  )
    return false;
  const list = operators[rule.kind];
  if (!Array.isArray(list) || !list.includes(rule.operator)) return false;
  if (rule.kind === "presence") return rule.value == null;
  return typeof rule.value === rule.kind && (rule.kind !== "number" || Number.isFinite(rule.value));
}
