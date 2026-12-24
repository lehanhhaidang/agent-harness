"""What each node type needs in its settings, and which variables it may read (spec P4-05, items 3-10).
Pure functions.

Only the shape of settings is checked here. Whether an agent, a tool, a model, or a knowledge base exists is
checked by the service against the workspace when a workflow is published.
"""

import re
from collections.abc import Iterable, Mapping
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ValidationError

from domain.inputs.forms import InputProblemError, check_options, check_schema
from domain.workflows.chat import is_chat_trigger
from domain.workflows.collections import Binding, FilterSettings
from domain.workflows.control import CONTROL_NODES
from domain.workflows.definition import Check as Check
from domain.workflows.definition import Definition, Settings
from domain.workflows.events import is_event_trigger
from domain.workflows.graph import ERROR, ON_ERROR_BRANCH, Graph, Node, Problem, upstream
from domain.workflows.resource_nodes import RESOURCE_NODES
from domain.workflows.service_catalog import SERVICE_NODES, SERVICES
from domain.workflows.structured import structured_problems
from domain.workflows.transform_nodes import TRANSFORM_NODES
from domain.workflows.variables import (
    INDEX,
    ITEM,
    LOOP_NAMES,
    REFERENCE,
    RESULT,
    ROUND,
    Reference,
    references,
    texts_in,
)
from enums.workflows import Effect, NodeType

STEP_TYPES = frozenset({NodeType.AGENT, NodeType.LLM, NodeType.TOOL})
"""What a For-each runs for each item."""
TOOL_MODES = frozenset({"allow", "approval"})
OPERATORS = frozenset(
    {"equals", "not_equals", "contains", "not_contains", "greater_than", "less_than", "is_empty", "is_not_empty"}
)
UNARY_OPERATORS = frozenset({"is_empty", "is_not_empty"})
ASK_KINDS = frozenset({"approval", "confirm", "choose", "form"})
MAX_REPLY_MINUTES = 30 * 24 * 60
SEND_OPERATIONS = ("send", "edit")
SEND_FILE_AS = ("document", "photo")
# What both Telegram and Discord show.
MAX_BUTTON_ROWS = 5
MAX_BUTTONS_IN_ROW = 5
SEND_FORMATS = frozenset({"markdown", "plain"})
RETRIEVAL_METHODS = frozenset({"hybrid", "vector", "full_text"})
FUSION_MODES = frozenset({"rrf", "weighted"})
NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
MAX_RETRIES = 3
MAX_TOP_K = 20
MAX_RULES = 20
MAX_OUTPUTS = 20
MAX_ARGUMENTS = 30
MAX_TEXT = 20_000
MAX_WAIT_HOURS = 720
MAX_LOOP_ROUNDS = 100
RESPONSE_SECONDS = 30
MAX_RESPONSE_SECONDS = 120
"""Below the web server's limit for one answer (`proxyTimeout`)."""
MAX_LOOP_WAIT_SECONDS = 3600
LOOP_LIMITS = frozenset({"fail", "continue"})
INNER_NAMES: Mapping[tuple[NodeType, str], frozenset[str]] = {
    (NodeType.FOR_EACH, "step"): frozenset({ITEM, INDEX}),
    (NodeType.LOOP, "step"): frozenset({ROUND}),
    (NodeType.LOOP, "until"): frozenset({ROUND, RESULT}),
    (NodeType.FOR_EACH, "output"): frozenset({ITEM, INDEX}),
}
"""Which loop names a setting may use; elsewhere they are unknown variables."""
FORM_TEXT: Mapping[str, int] = {"title": 200, "description": 2000}
"""What the public form shows above its fields, and how long each may be."""
CONTAINER_NAMES: Mapping[NodeType, frozenset[str]] = {
    NodeType.FOR_EACH: frozenset({ITEM, INDEX}),
    NodeType.LOOP: frozenset({ROUND}),
}
"""Which loop names every step inside a container may use."""
AFTER_INSIDE = frozenset({"output", "until"})
"""Settings of a container read after its steps ran, so they may name those steps."""


def node_problems(graph: Graph) -> list[Problem]:
    """Every node's settings and variable problems."""
    problems: list[Problem] = []
    for node in graph.nodes:
        container = graph.by_key.get(node.parent) if node.parent else None
        if node.disabled or (container and container.disabled):
            continue
        if (node.type, node.version) not in REGISTRY:
            problems.append(Problem("node_version_unavailable", node.key))
            continue
        if node.type is NodeType.RESPOND_TO_WEBHOOK and not _webhook_waits(graph):
            problems.append(Problem("needs_waiting_webhook", node.key))
        if "source" in node.settings:
            problems.extend(_source_problems(graph, node, node.settings["source"]))
        config = node.settings.get("structured")
        if isinstance(config, Mapping) and config.get("source"):
            problems.extend(_source_problems(graph, node, config["source"]))
        # A settings model and the shared failure check may both name the same setting.
        for found in dict.fromkeys(settings_problems(node.type, node.settings, node.version)):
            setting, code = found if isinstance(found, tuple) else (found, "setting_invalid")
            problems.append(Problem(code, node.key, setting))
        if node.type is not NodeType.FILTER:
            problems.extend(_variable_problems(graph, node))
    return problems


def _webhook_waits(graph: Graph) -> bool:
    return any(response_seconds(node.settings) for node in graph.nodes if node.type is NodeType.START)


def response_seconds(start: Settings) -> int | None:
    """How long a webhook call waits for the run's answer; None when it is answered at once."""
    if not start.get("webhook") or start.get("response") != "wait":
        return None
    return start.get("response_seconds", RESPONSE_SECONDS)


def settings_problems(kind: NodeType, settings: Settings, version: int = 1) -> Iterable[str | tuple[str, str]]:
    yield from REGISTRY[kind, version].check(settings)
    if REGISTRY[kind, version].can_fail:
        yield from _check_failure(settings)
    for text in texts_in(settings):
        if len(text) > MAX_TEXT:
            yield ("settings", "text_too_long")


def _missing(settings: Settings, *names: str) -> Iterable[tuple[str, str]]:
    for name in names:
        value = settings.get(name)
        if value is None or (isinstance(value, str | list | Mapping) and not value):
            yield (name, "setting_required")


def _is_map(value: Any) -> bool:
    return isinstance(value, Mapping)


def _is_int(value: Any, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _check_model(settings: Settings) -> Iterable[str | tuple[str, str]]:
    model = settings.get("model")
    if not isinstance(model, Mapping) or not model.get("provider") or not model.get("model"):
        yield ("model", "setting_required")


def _check_failure(settings: Settings) -> Iterable[str]:
    if not _is_int(settings.get("retry", 0), 0, MAX_RETRIES):
        yield "retry"
    if settings.get("on_error", "stop") not in {"stop", ON_ERROR_BRANCH}:
        yield "on_error"


def _is_form(form: Any) -> bool:
    return isinstance(form, Mapping) and all(
        isinstance(form.get(name, ""), str) and len(form.get(name, "")) <= length for name, length in FORM_TEXT.items()
    )


def _check_start(settings: Settings) -> Iterable[str | tuple[str, str]]:
    inputs = settings.get("inputs")
    if inputs is not None:
        try:
            check_schema(inputs, secrets_allowed=False)
        except InputProblemError:
            yield "inputs"
    if not isinstance(settings.get("webhook", False), bool):
        yield "webhook"
    if settings.get("response", "accepted") not in {"accepted", "wait"}:
        yield "response"
    if not _is_int(settings.get("response_seconds", RESPONSE_SECONDS), 1, MAX_RESPONSE_SECONDS):
        yield "response_seconds"
    if settings.get("chat") is not None and not is_chat_trigger(settings["chat"]):
        yield "chat"
    if settings.get("sse") is not None and not is_event_trigger(settings["sse"]):
        yield "sse"
    yield from _check_form(settings.get("form"), inputs)
    yield from _check_schedule(settings.get("schedule"))


def _check_form(form: Any, inputs: Any) -> Iterable[str | tuple[str, str]]:
    """The public form shows `inputs`, so it needs at least one."""
    if form is None:
        return
    if not _is_form(form):
        yield "form"
    if not inputs:
        yield ("inputs", "form_needs_fields")


def _check_schedule(schedule: Any) -> Iterable[str | tuple[str, str]]:
    if schedule is None:
        return
    if not isinstance(schedule, Mapping) or not isinstance(schedule.get("cron"), str) or not schedule["cron"].strip():
        yield ("schedule", "setting_required")
        return
    if not _is_zone(schedule.get("timezone", "UTC")):
        yield ("schedule", "invalid_timezone")
    if schedule.get("missed", "once") not in {"once", "skip"} or not isinstance(
        schedule.get("skip_if_running", True), bool
    ):
        yield "schedule"


def _is_zone(name: Any) -> bool:
    if not isinstance(name, str) or not name:
        return False
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


def _check_agent(settings: Settings) -> Iterable[str | tuple[str, str]]:
    yield from structured_problems(settings)
    yield from _missing(settings, "message")
    mode = settings.get("mode")
    if mode == "use":
        yield from _missing(settings, "agent_id")
    elif mode == "define":
        yield from _check_model(settings)
        yield from _missing(settings, "instructions")
        yield from _check_tools(settings.get("tools", []))
        if not isinstance(settings.get("knowledge_base_ids", []), list):
            yield "knowledge_base_ids"
    else:
        yield ("mode", "setting_required")


def _check_tools(tools: Any) -> Iterable[str]:
    if not isinstance(tools, list):
        yield "tools"
        return
    names = [tool.get("name") for tool in tools if isinstance(tool, Mapping)]
    valid = all(isinstance(t, Mapping) and t.get("mode", "allow") in TOOL_MODES for t in tools)
    if len(names) != len(tools) or len(set(names)) != len(names) or not all(names) or not valid:
        yield "tools"


def _check_llm(settings: Settings) -> Iterable[str | tuple[str, str]]:
    yield from _check_model(settings)
    yield from _missing(settings, "message")
    yield from structured_problems(settings)
    if not isinstance(settings.get("json", False), bool):
        yield "json"


def _check_tool(settings: Settings) -> Iterable[str | tuple[str, str]]:
    yield from _missing(settings, "tool")
    arguments = settings.get("arguments", {})
    if not isinstance(arguments, Mapping) or len(arguments) > MAX_ARGUMENTS:
        yield "arguments"
    if settings.get("mode", "allow") not in TOOL_MODES:
        yield "mode"


def _check_knowledge(settings: Settings) -> Iterable[str | tuple[str, str]]:
    yield from _missing(settings, "knowledge_base_ids", "query")
    if not _is_int(settings.get("top_k", 5), 1, MAX_TOP_K):
        yield "top_k"
    if settings.get("method", "hybrid") not in RETRIEVAL_METHODS:
        yield "method"
    if settings.get("fusion_mode", "rrf") not in FUSION_MODES:
        yield "fusion_mode"
    weight = settings.get("vector_weight", 0.7)
    if isinstance(weight, bool) or not isinstance(weight, int | float) or not 0.0 <= float(weight) <= 1.0:
        yield "vector_weight"
    threshold = settings.get("score_threshold")
    if threshold is not None and (
        isinstance(threshold, bool) or not isinstance(threshold, int | float) or not 0.0 <= float(threshold) <= 1.0
    ):
        yield "score_threshold"
    rerank_enabled = settings.get("rerank_enabled", False)
    if not isinstance(rerank_enabled, bool):
        yield "rerank_enabled"
    elif rerank_enabled:
        provider = settings.get("rerank_provider")
        model = settings.get("rerank_model")
        if not isinstance(provider, str) or not provider.strip():
            yield "rerank_provider"
        if not isinstance(model, str) or not model.strip():
            yield "rerank_model"


def _check_condition(settings: Settings) -> Iterable[str | tuple[str, str]]:
    if settings.get("match", "all") not in {"all", "any"}:
        yield "match"
    rules = settings.get("rules")
    if not isinstance(rules, list) or not rules:
        yield ("rules", "setting_required")
        return
    if len(rules) > MAX_RULES or not all(_rule_ok(rule) for rule in rules):
        yield "rules"


def _rule_ok(rule: Any) -> bool:
    if not isinstance(rule, Mapping) or rule.get("operator") not in OPERATORS:
        return False
    if not isinstance(rule.get("left"), str) or not rule["left"]:
        return False
    return rule["operator"] in UNARY_OPERATORS or isinstance(rule.get("right"), str)


def _check_for_each(settings: Settings) -> Iterable[str | tuple[str, str]]:
    yield from _check_items(settings)
    yield from _check_step(settings)


def _check_items(settings: Settings) -> Iterable[str | tuple[str, str]]:
    size = settings.get("batch_size", 1)
    if type(size) is not int or size < 1:
        yield ("batch_size", "invalid_batch_size")
    if type(settings.get("flatten", False)) is not bool:
        yield "flatten"
    listed = settings.get("list")
    if not isinstance(listed, str) or not REFERENCE.fullmatch(listed.strip()):
        yield ("list", "variable_required")
    if settings.get("on_failure", "stop") not in {"stop", "skip"}:
        yield "on_failure"
    if not isinstance(settings.get("output", ""), str):
        yield "output"


def _check_loop(settings: Settings) -> Iterable[str | tuple[str, str]]:
    yield from _check_step(settings)
    yield from _check_rounds(settings)


def _check_rounds(settings: Settings) -> Iterable[str | tuple[str, str]]:
    until = settings.get("until")
    if not isinstance(until, Mapping):
        yield ("until", "setting_required")
    else:
        for found in _check_condition(until):
            yield ("until", found[1]) if isinstance(found, tuple) else "until"
    if not _is_int(settings.get("wait_seconds", 30), 0, MAX_LOOP_WAIT_SECONDS):
        yield "wait_seconds"
    if not _is_int(settings.get("max_rounds", 10), 1, MAX_LOOP_ROUNDS):
        yield "max_rounds"
    if settings.get("on_limit", "fail") not in LOOP_LIMITS:
        yield "on_limit"


def _check_step(settings: Settings) -> Iterable[str | tuple[str, str]]:
    step = settings.get("step")
    kind = step.get("type") if isinstance(step, Mapping) else None
    if kind not in STEP_TYPES or not isinstance(step, Mapping):
        yield ("step", "setting_required")
        return
    inner = step.get("settings", {})
    if not isinstance(inner, Mapping):
        yield "step"
        return
    for found in settings_problems(NodeType(kind), inner):
        setting = found[0] if isinstance(found, tuple) else found
        yield (f"step.{setting}", found[1] if isinstance(found, tuple) else "setting_invalid")


def _check_ask(settings: Settings) -> Iterable[str | tuple[str, str]]:
    kind = settings.get("kind")
    if kind not in ASK_KINDS:
        yield ("kind", "setting_required")
    yield from _missing(settings, "message")
    if not _is_int(settings.get("wait_hours", 24), 1, MAX_WAIT_HOURS):
        yield "wait_hours"
    try:
        if kind == "choose":
            options = settings.get("options") or []
            check_options([(str(o.get("id", "")), str(o.get("label", ""))) for o in options if isinstance(o, Mapping)])
            if len(options) != len([o for o in options if isinstance(o, Mapping)]):
                yield "options"
        if kind == "form":
            check_schema(settings.get("fields") or {}, secrets_allowed=False)
    except InputProblemError:
        yield "options" if kind == "choose" else "fields"


def _check_template(settings: Settings) -> Iterable[str | tuple[str, str]]:
    yield from _missing(settings, "text")


def _check_send(settings: Settings) -> Iterable[str | tuple[str, str]]:
    yield from _missing(settings, "connection_id", "chat", "message")
    yield from _check_message(settings)
    if not isinstance(settings.get("mention_everyone", False), bool):
        yield "mention_everyone"
    if settings.get("operation", "send") not in SEND_OPERATIONS:
        yield "operation"
    if settings.get("operation") == "edit":
        yield from _missing(settings, "message_id")


def _check_reply(settings: Settings) -> Iterable[str | tuple[str, str]]:
    yield from _missing(settings, "message")
    yield from _check_message(settings)
    if not isinstance(settings.get("wait", False), bool):
        yield "wait"
    minutes = settings.get("wait_minutes", 60)
    if not isinstance(minutes, int) or isinstance(minutes, bool) or not 1 <= minutes <= MAX_REPLY_MINUTES:
        yield "wait_minutes"


def _check_message(settings: Settings) -> Iterable[str]:
    """How a message to a chat app looks."""
    if settings.get("format", "markdown") not in SEND_FORMATS:
        yield "format"
    if not isinstance(settings.get("file", ""), str):
        yield "file"
    for flag in ("caption", "silent"):
        if not isinstance(settings.get(flag, False), bool):
            yield flag
    if settings.get("file_as", "document") not in SEND_FILE_AS:
        yield "file_as"
    if not _buttons_ok(settings.get("buttons", [])):
        yield "buttons"


def _buttons_ok(rows: Any) -> bool:
    return (
        isinstance(rows, list)
        and len(rows) <= MAX_BUTTON_ROWS
        and all(isinstance(row, list) and 0 < len(row) <= MAX_BUTTONS_IN_ROW for row in rows)
        and all(isinstance(b, Mapping) and _button_ok(b) for row in rows for b in row)
    )


def _button_ok(button: Mapping[str, Any]) -> bool:
    """A button opens an address or gives a value back, not both."""
    does = [name for name in ("url", "value") if button.get(name) not in (None, "")]
    return _text(button.get("text")) and len(does) == 1 and _text(button[does[0]])


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _check_end(settings: Settings) -> Iterable[str]:
    outputs = settings.get("outputs", [])
    if not isinstance(outputs, list) or len(outputs) > MAX_OUTPUTS:
        yield "outputs"
        return
    names = [o.get("name") for o in outputs if isinstance(o, Mapping) and isinstance(o.get("value"), str)]
    if (
        len(names) != len(outputs)
        or len(set(names)) != len(names)
        or not all(isinstance(name, str) and NAME.match(name) for name in names)
    ):
        yield "outputs"


def _check_filter(settings: Settings) -> Iterable[str]:
    try:
        FilterSettings.model_validate(settings)
    except ValidationError as error:
        for issue in error.errors():
            yield str(issue["loc"][0]) if issue["loc"] else "settings"


def _source_problems(graph: Graph, node: Node, raw: Any) -> Iterable[Problem]:
    try:
        binding = Binding.model_validate(raw)
    except ValidationError:
        return
    source = graph.by_key.get(binding.node_key)
    if (
        not source
        or source.key not in upstream(graph, node.key)
        or binding.path[0] not in _fields(graph, source)
        or binding.port != "out"
        and binding.port not in handles(source)
    ):
        disabled = source is not None and source.disabled
        yield Problem("disabled_reference" if disabled else "unknown_variable", node.key, "source")


def _step_effect(settings: Settings) -> Effect:
    """A For-each or Loop acts as its inner step does. A step that cannot be read yet counts as a write."""
    step = settings.get("step")
    if not isinstance(step, Mapping) or step.get("type") not in STEP_TYPES:
        return Effect.WRITE
    return REGISTRY[NodeType(step["type"]), 1].effect_of(step.get("settings") or {})


def register(definitions: Iterable[Definition]) -> dict[tuple[NodeType, int], Definition]:
    registry = {}
    for definition in definitions:
        key = (definition.kind, definition.version)
        if key in registry:
            raise ValueError(f"Duplicate workflow node {key}")
        registry[key] = definition
    return registry


REGISTRY = register(
    [
        *TRANSFORM_NODES,
        *CONTROL_NODES,
        *RESOURCE_NODES,
        *SERVICE_NODES,
        Definition(
            NodeType.START,
            "flow",
            frozenset({"inputs", "time", "trigger", "body", "caller", "message"}),
            _check_start,
            input_ports=(),
            summary=("schedule", "webhook", "form", "chat", "sse"),
        ),
        Definition(
            NodeType.AGENT,
            "ai",
            frozenset({"answer", "sources"}),
            _check_agent,
            effect=Effect.WRITE,
            costly=True,
            can_fail=True,
            summary=("message",),
            collection_fields=("items",),
        ),
        Definition(
            NodeType.LLM,
            "ai",
            frozenset({"text", "json"}),
            _check_llm,
            collection_fields=("items",),
            effect=Effect.READ,
            costly=True,
            can_fail=True,
            summary=("model", "message"),
        ),
        Definition(
            NodeType.TOOL,
            "tools",
            frozenset({"text", "json"}),
            _check_tool,
            effect=Effect.WRITE,
            can_fail=True,
            summary=("tool",),
        ),
        Definition(
            NodeType.KNOWLEDGE,
            "tools",
            frozenset({"passages", "text"}),
            _check_knowledge,
            effect=Effect.READ,
            can_fail=True,
            summary=("query",),
        ),
        Definition(
            NodeType.CONDITION, "flow", frozenset(), _check_condition, ports=("true", "false"), summary=("rules",)
        ),
        Definition(
            NodeType.FOR_EACH,
            "flow",
            frozenset({"results"}),
            _check_for_each,
            effect=_step_effect,
            costly=True,
            summary=("list",),
        ),
        Definition(
            NodeType.LOOP,
            "flow",
            frozenset({"result", "rounds"}),
            _check_loop,
            effect=_step_effect,
            costly=True,
            summary=("until", "max_rounds"),
        ),
        Definition(
            NodeType.FOR_EACH,
            "flow",
            frozenset({"results"}),
            _check_items,
            version=2,
            container=True,
            can_fail=True,
            can_retry=False,
            summary=("list",),
        ),
        Definition(
            NodeType.LOOP,
            "flow",
            frozenset({"result", "rounds"}),
            _check_rounds,
            version=2,
            container=True,
            can_fail=True,
            can_retry=False,
            summary=("until", "max_rounds"),
        ),
        Definition(
            NodeType.ASK,
            "people",
            frozenset({"decision", "answer", "answered_by"}),
            _check_ask,
            effect=Effect.WRITE,
            summary=("kind", "message"),
            ports=("out", "approved", "rejected"),
            dynamic_ports=lambda s: ("approved", "rejected") if s.get("kind") == "approval" else ("out",),
        ),
        Definition(NodeType.TEMPLATE, "data", frozenset({"text"}), _check_template, summary=("text",)),
        Definition(
            NodeType.SEND,
            "channels",
            frozenset({"message_ids", "chat"}),
            _check_send,
            effect=Effect.WRITE,
            can_fail=True,
            can_retry=False,
            summary=("chat", "message"),
        ),
        Definition(
            NodeType.REPLY,
            "channels",
            frozenset({"message_ids", "message", "answer", "button"}),
            _check_reply,
            effect=Effect.WRITE,
            can_fail=True,
            can_retry=False,
            summary=("message",),
        ),
        Definition(NodeType.END, "data", frozenset(), _check_end, ports=(), summary=("outputs",)),
        Definition(
            NodeType.FILTER,
            "data",
            frozenset({"items", "received", "kept", "removed"}),
            _check_filter,
            mode="collection",
            aliases=("where",),
            summary=("rules",),
            form="rules",
            collection_fields=("items",),
        ),
    ]
)


def is_container(node: Node | None) -> bool:
    spec = REGISTRY.get((node.type, node.version)) if node else None
    return bool(spec and spec.container)


def can_fail(node: Node) -> bool:
    """Whether the node has the error branch."""
    spec = REGISTRY.get((node.type, node.version))
    return bool(spec and spec.can_fail and not node.disabled)


def can_retry(node: Node) -> bool:
    """Whether the node's `retry` setting applies."""
    return can_fail(node) and REGISTRY[node.type, node.version].can_retry


def can_disable(node: Node) -> bool:
    """Only a step with one way in and one way out can pass its input on instead of running."""
    spec = REGISTRY.get((node.type, node.version))
    return bool(spec and len(spec.input_ports) == 1 and spec.active_ports(node.settings) == ("out",))


def costly(node: Node) -> bool:
    """Whether running the node may spend model tokens or start other work."""
    return not node.disabled and REGISTRY[node.type, node.version].costly


def effect_of(node: Node) -> Effect:
    """What running the node may change. The node's version must be registered. A container changes nothing by
    itself; its steps have their own effects."""
    return Effect.NONE if node.disabled else REGISTRY[node.type, node.version].effect_of(node.settings)


def _has_error_branch(node: Node) -> bool:
    spec = REGISTRY.get((node.type, node.version))
    return bool(spec and spec.can_fail and node.settings.get("on_error") == ON_ERROR_BRANCH)


def handles(node: Node) -> frozenset[str]:
    """Resolve ports for the exact version in the graph, including draft settings."""
    spec = REGISTRY.get((node.type, node.version))
    if not spec:
        return frozenset()
    result = set(spec.active_ports(node.settings))
    if _has_error_branch(node):
        result.add(ERROR)
    return frozenset(result)


def outputs_of(node: Node) -> frozenset[str]:
    definition = REGISTRY.get((node.type, node.version))
    fields = definition.outputs if definition else frozenset()
    if node.type in {NodeType.AGENT, NodeType.LLM} and node.settings.get("structured"):
        fields |= {"items", "structured"}
    if _has_error_branch(node):
        fields |= {ERROR}
    return fields


def producers(graph: Graph, key: str) -> list[Node]:
    """The nodes whose outputs `key` gives: itself, or for a disabled node the ones it passes on."""
    found: list[Node] = []
    seen: set[str] = set()
    pending = [key]
    while pending:
        current = pending.pop()
        node = graph.by_key.get(current)
        if node is None or current in seen:
            continue
        seen.add(current)
        if node.disabled:
            pending.extend(edge.source for edge in graph.incoming(current))
        else:
            found.append(node)
    return found


def _fields(graph: Graph, source: Node) -> frozenset[str]:
    """What later nodes can read from `source`. A disabled node offers only what every node before it offers."""
    given = [outputs_of(node) for node in producers(graph, source.key)]
    return frozenset.intersection(*given) if given else frozenset()


def _variable_problems(graph: Graph, node: Node) -> Iterable[Problem]:
    before = upstream(graph, node.key)
    container = graph.by_key.get(node.parent) if node.parent else None
    given = CONTAINER_NAMES.get(container.type, frozenset()) if container else frozenset()
    for setting, value in node.settings.items():
        after = is_container(node) and setting in AFTER_INSIDE
        inner = given | (INNER_NAMES.get((node.type, setting), frozenset()) if after or _is_map(value) else frozenset())
        per_row = node.type in SERVICES or (
            node.type in {NodeType.HTTP_REQUEST, NodeType.RSS_FEED_READ}
            and setting in {"url", "headers", "body", "query"}
        )
        if per_row and node.settings.get("source"):
            inner |= {ITEM, INDEX}
        known = before | {child.key for child in graph.nodes if after and child.parent == node.key}
        for text in texts_in(value):
            for ref in references(text):
                code = _reference_problem(graph, known, ref, inner)
                if code is not None:
                    yield Problem(code, node.key, setting)


def _reference_problem(graph: Graph, before: set[str], ref: Reference, inner: frozenset[str]) -> str | None:
    if ref.node in LOOP_NAMES:
        bare = ref.node in {INDEX, ROUND}
        return None if ref.node in inner and not (bare and ref.path) else "unknown_variable"
    source = graph.by_key.get(ref.node)
    if source is None:
        return "unknown_variable"
    if ref.node not in before:
        return "variable_not_upstream"
    if not ref.path or ref.path[0] not in _fields(graph, source):
        return "disabled_reference" if source.disabled else "unknown_field"
    if source.type is NodeType.START and ref.path[0] == "inputs" and len(ref.path) > 1:
        properties = (source.settings.get("inputs") or {}).get("properties", {})
        if ref.path[1] not in properties:
            return "unknown_field"
    return None
