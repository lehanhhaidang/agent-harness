"""What each node does when it runs (spec P4-05, items 4-9)."""

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import timedelta
from functools import partial
from typing import Any
from uuid import UUID, uuid4

from domain.workflows.collections import CollectionContext, CollectionError, FilterSettings, filter_rows
from domain.workflows.graph import APPROVED, FALSE, OUT, REJECTED, TRUE
from domain.workflows.nodes import REGISTRY
from domain.workflows.values import (
    Scope,
    VariableMissingError,
    all_or_any,
    as_list,
    as_text,
    evaluate_rule,
    fill,
    resolve,
)
from enums.workflows import NodeType, WorkflowRequestStatus
from services.channels.contracts import MENU_CALLBACK_PREFIX, QUESTION_CALLBACK_PREFIX, LinkButton, ValueButton
from services.workflows.control import CONTROL_RUNNERS
from services.workflows.file_operations import read_file
from services.workflows.resource_steps import RESOURCE_RUNNERS
from services.workflows.run_contracts import (
    ASKS_THE_PERSON,
    CHAT_RESTARTED,
    DefinedAgent,
    KnowledgeSearch,
    NewRequest,
    NodeFailedError,
    NodeResult,
    NodeWaitingError,
    RequestState,
    SendDraft,
    SendLaterError,
    WorkflowAgents,
)
from services.workflows.service_steps import SERVICE_RUNNERS
from services.workflows.step_contracts import Step as Step
from services.workflows.step_contracts import StepTools as StepTools
from services.workflows.structured_steps import structured
from services.workflows.transform_steps import TRANSFORM_RUNNERS

MAX_FILES = 10
"""Files one Send step may attach; each is a message of its own."""

FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)


def run_step(step: Step, deps: StepTools) -> NodeResult:
    """Raises `NodeFailedError`; a missing variable is `variable_missing`."""
    try:
        runner = RUNNERS[step.kind, step.version]
        if step.kind in (NodeType.AGENT, NodeType.LLM) and "structured" in step.settings:
            return structured(step, deps, runner)
        return runner(step, deps)
    except VariableMissingError as error:
        raise NodeFailedError("variable_missing", f"No value for {{{{{error.reference}}}}}.") from error


def _filter(step: Step, deps: StepTools) -> NodeResult:
    context = CollectionContext(str(step.run_id), deps.limits.max_body_bytes)
    try:
        output = filter_rows(FilterSettings.model_validate(step.settings), step.scope, context, step.linked)
    except CollectionError as error:
        raise NodeFailedError(error.code, str(error)) from error
    return NodeResult(output, OUT)


def _start(step: Step, deps: StepTools) -> NodeResult:  # noqa: ARG001 - same signature for every node
    return NodeResult(outputs=step.scope.get(step.key, {}), handle=OUT)


def _template(step: Step, deps: StepTools) -> NodeResult:  # noqa: ARG001
    return NodeResult(outputs={"text": fill(str(step.settings.get("text", "")), step.scope)}, handle=OUT)


def _condition(step: Step, deps: StepTools) -> NodeResult:  # noqa: ARG001
    results = [
        evaluate_rule(rule["operator"], fill(rule["left"], step.scope), fill(str(rule.get("right", "")), step.scope))
        for rule in step.settings.get("rules", [])
    ]
    passed = all_or_any(str(step.settings.get("match", "all")), results)
    return NodeResult(outputs={"result": passed}, handle=TRUE if passed else FALSE)


def _end(step: Step, deps: StepTools) -> NodeResult:  # noqa: ARG001
    outputs = {item["name"]: resolve(item["value"], step.scope) for item in step.settings.get("outputs", [])}
    return NodeResult(outputs=outputs, handle=OUT)


def _message(step: Step) -> str:
    # Structured prompts have already been rendered before attaching untrusted item data.
    if "structured" in step.settings:
        return str(step.settings["message"])
    return fill(str(step.settings["message"]), step.scope)


def _llm(step: Step, deps: StepTools) -> NodeResult:
    answer = deps.models.complete(
        step.workspace_id,
        step.settings["model"],
        fill(str(step.settings.get("instructions", "")), step.scope),
        _message(step),
    )
    outputs: dict[str, Any] = {"text": answer.text}
    if step.settings.get("json"):
        parsed = _json(answer.text)
        if parsed is None:
            raise NodeFailedError("invalid_json", "The model's answer is not valid JSON.")
        outputs["json"] = parsed
    return NodeResult(outputs, OUT, answer.input_tokens, answer.output_tokens)


def _tool(step: Step, deps: StepTools) -> NodeResult:
    arguments = {name: resolve(str(value), step.scope) for name, value in step.settings.get("arguments", {}).items()}
    if step.settings.get("mode") == "approval":
        details = {"tool": str(step.settings["tool"]), "arguments": arguments}
        state = _asked(step, deps, Question("tool", f"Run {details['tool']}?", details, 24))
        if state.status != "answered":
            raise NodeFailedError("tool_call_rejected", "An admin did not approve this tool call.")
    key = f"workflow:{step.run_id}:{step.key}:{step.attempt}"
    text = deps.tools.call(step.workspace_id, step.run_id, str(step.settings["tool"]), arguments, key)
    outputs: dict[str, Any] = {"text": text}
    parsed = _json(text)
    if parsed is not None:
        outputs["json"] = parsed
    return NodeResult(outputs, OUT)


def _knowledge(step: Step, deps: StepTools) -> NodeResult:
    raw_threshold = step.settings.get("score_threshold")
    raw_provider = step.settings.get("rerank_provider")
    raw_model = step.settings.get("rerank_model")
    request = KnowledgeSearch(
        knowledge_base_ids=[str(kb) for kb in step.settings.get("knowledge_base_ids", [])],
        query=fill(str(step.settings["query"]), step.scope),
        top_k=int(step.settings.get("top_k", 5)),
        method=str(step.settings.get("method", "hybrid")),
        fusion_mode=str(step.settings.get("fusion_mode", "rrf")),
        vector_weight=float(step.settings.get("vector_weight", 0.7)),
        score_threshold=None if raw_threshold is None or raw_threshold == "" else float(raw_threshold),
        rerank_enabled=bool(step.settings.get("rerank_enabled", False)),
        rerank_provider=str(raw_provider).strip() or None if raw_provider else None,
        rerank_model=str(raw_model).strip() or None if raw_model else None,
    )
    passages = deps.knowledge.search(step.workspace_id, request)
    listed = [{"document": p.document, "text": p.text, "score": p.score} for p in passages]
    return NodeResult({"passages": listed, "text": "\n\n".join(p.text for p in passages)}, OUT)


def _agent(step: Step, deps: StepTools) -> NodeResult:
    """Run the agent on its hidden `workflow` channel and wait until it answers."""
    if deps.agents is None:
        raise NodeFailedError("agent_unavailable")
    chat_run = step.earlier.get("chat_run_id")
    if chat_run is None:
        agent_id = _agent_of(step, deps.agents)
        message = _message(step)
        agents = deps.agents
        started = agents.create(step.workspace_id, agent_id, message, step.reserved_id)
        raise NodeWaitingError(started, {"chat_run_id": str(started)}, then=lambda: agents.launch(started))
    state = deps.agents.state(UUID(str(chat_run)))
    if not state.finished:
        raise NodeWaitingError(UUID(str(chat_run)), step.earlier)
    if state.error_code:
        raise NodeFailedError(state.error_code, "The agent could not answer.")
    outputs = {"answer": state.answer, "sources": list(state.sources), "chat_run_id": str(chat_run)}
    return NodeResult(outputs, OUT, state.input_tokens, state.output_tokens)


def _agent_of(step: Step, agents: WorkflowAgents) -> UUID:
    settings = step.settings
    if settings.get("mode") == "use":
        try:
            return UUID(str(settings["agent_id"]))
        except ValueError as error:
            raise NodeFailedError("agent_not_found", "The chosen agent no longer exists.") from error
    if step.workflow_id is None:
        raise NodeFailedError("agent_unavailable")
    tools = tuple((str(t["name"]), str(t.get("mode", "allow"))) for t in settings.get("tools", []))
    defined = DefinedAgent(
        workflow_id=step.workflow_id,  # pyrefly: ignore[bad-argument-type]
        node_key=step.node_key,
        model=settings["model"],
        instructions=str(settings["instructions"]),
        tools=tools,
    )
    return agents.defined(step.workspace_id, defined)


def _ask(step: Step, deps: StepTools) -> NodeResult:
    kind = str(step.settings["kind"])
    details = {name: step.settings[name] for name in ("options", "fields") if name in step.settings}
    message = fill(str(step.settings["message"]), step.scope)
    state = _asked(step, deps, Question(kind, message, details, int(step.settings.get("wait_hours", 24))))
    answered = state.status == "answered"
    if kind == "approval":
        outputs = {"decision": "approved" if answered else "rejected", "answered_by": state.decided_by}
        return NodeResult(outputs, APPROVED if answered else REJECTED)
    if not answered:
        raise NodeFailedError("no_answer", "Nobody answered in time." if state.status == "expired" else "Declined.")
    return NodeResult({"answer": dict(state.answer or {}), "answered_by": state.decided_by}, OUT)


@dataclass(frozen=True, slots=True)
class Question:
    kind: str
    message: str
    details: Mapping[str, Any]
    hours: int


def _asked(step: Step, deps: StepTools, question: Question) -> RequestState:
    """The decided request of this step; asks first, and waits while nobody decided."""
    if deps.requests is None:
        raise NodeFailedError("ask_unavailable")
    request = step.earlier.get("request_id")
    if request is None:
        new = NewRequest(
            id=step.reserved_id,
            run_id=step.run_id,
            node_key=step.key,
            kind=question.kind,
            message=question.message,
            details=question.details,
            expires_at=deps.clock() + timedelta(hours=question.hours),
        )
        created = deps.requests.create(step.workspace_id, new)
        raise NodeWaitingError(created, {"request_id": str(created)})
    state = deps.requests.state(UUID(str(request)))
    if state.status == "pending":
        raise NodeWaitingError(UUID(str(request)), step.earlier)
    return state


def _attached(step: Step, deps: StepTools) -> list[tuple[str, bytes]]:
    """The files the `file` setting names: one file, or the items of a step that makes files."""
    setting = str(step.settings.get("file") or "").strip()
    if not setting:
        return []
    if deps.resources is None:
        raise NodeFailedError("resources_unavailable")
    value = resolve(setting, step.scope)
    entries = value if isinstance(value, list) else [value]
    if len(entries) > MAX_FILES:
        raise NodeFailedError("too_many_files", f"There are {len(entries)} files; at most {MAX_FILES} can be sent.")
    if not entries or not all(isinstance(e, dict) for e in entries):
        raise NodeFailedError("file_required")
    return [read_file(step, deps.resources, e.get("json", e)) for e in entries]


def _send(step: Step, deps: StepTools) -> NodeResult:
    """Send the message through a connection, part by part, then its files (spec P4-08, items 9-13), or change one
    sent before (spec W10-04).

    A temporary failure waits and retries without holding a worker; parts already sent are not sent again. A dead
    worker mid-send fails the node as `delivery_outcome_unknown` (the run service's recovery), so nothing is sent
    twice; an edit is safe to repeat and simply runs again."""
    if deps.channels is None:
        raise NodeFailedError("send_unavailable")
    connection = str(step.settings["connection_id"])
    chat = fill(str(step.settings["chat"]), step.scope).strip()
    if not chat:
        raise NodeFailedError("chat_missing", "The chat is empty.")
    editing = step.settings.get("operation") == "edit"
    # Files are read and buttons checked before the first message, so a mistake in them sends nothing.
    messages = deps.channels.compose(step.workspace_id, connection, _draft(step, deps, editing=editing))
    if not messages:
        raise NodeFailedError("message_empty", "The message is empty.")
    if not editing:
        return _send_all(step, deps, chat, messages, partial(deps.channels.send, step.workspace_id, connection, chat))
    target, change = _edited(step, messages), deps.channels.replace

    def edit(message: Any) -> str:
        change(step.workspace_id, connection, chat, target, message)
        return target

    return _send_all(step, deps, chat, messages, edit)


def _reply(step: Step, deps: StepTools) -> NodeResult:
    """Answer the conversation the run came from (spec W10-10). Sent and retried like Send; the text stays in the
    conversation. With `wait` it then waits for what the person writes or presses (spec W10-11)."""
    if question := step.earlier.get("request_id"):
        return _answered(step, deps, UUID(str(question)))
    text = fill(str(step.settings["message"]), step.scope)
    if step.is_test:
        return NodeResult({"message_ids": [], "message": text, **UNANSWERED}, OUT)
    if step.chat is None:
        raise NodeFailedError("no_chat", "No chat message or agent started this run, so there is nobody to answer.")
    if deps.chats is None or deps.channels is None:
        raise NodeFailedError("send_unavailable")
    target = deps.chats.target(step.workspace_id, step.chat)
    if target is None:
        raise NodeFailedError("chat_closed", "The chat is gone, its bot is off, or the person may no longer write.")
    if not text.strip():
        raise NodeFailedError("message_empty", "The message is empty.")
    outside = target.connection_id is None
    if target.connection_id is None:
        if step.settings.get("file") or step.settings.get("buttons"):
            raise NodeFailedError("reply_text_only", "This chat takes text only, without files or buttons.")
        result = NodeResult({"message_ids": [str(step.reserved_id)], "message": text}, OUT)
        deps.chats.say(step.run_id, step.workspace_id, step.chat, step.reserved_id, text)
    else:
        connection = str(target.connection_id)
        messages = deps.channels.compose(step.workspace_id, connection, _draft(step, deps, editing=False))
        send = partial(deps.channels.send, step.workspace_id, connection, target.chat)
        sent = _send_all(step, deps, target.chat, messages, send)
        result = replace(sent, outputs={**sent.outputs, "message": text})
        deps.chats.keep(step.workspace_id, step.chat, step.reserved_id, text)
    result = replace(result, outputs={**result.outputs, **UNANSWERED})
    if _asks(step):
        _ask_person(step, deps, result.outputs, partial(deps.chats.asked, step.run_id) if outside else None)
    return result


UNANSWERED: Mapping[str, Any] = {"answer": None, "button": None}


def _ask_person(step: Step, deps: StepTools, outputs: Mapping[str, Any], asked: Callable[[], None] | None) -> None:
    """Store the question that was just sent and wait. Raises `NodeWaitingError`."""
    if deps.requests is None:
        raise NodeFailedError("ask_unavailable")
    requests, later = deps.requests, deps.later
    question = NewRequest(
        id=step.reserved_id,
        run_id=step.run_id,
        node_key=step.key,
        kind=ASKS_THE_PERSON,
        message=str(outputs["message"]),
        details={"message_ids": outputs["message_ids"]},
        expires_at=deps.clock() + timedelta(minutes=int(step.settings.get("wait_minutes", 60))),
        conversation_id=step.chat,
    )
    created = requests.create(step.workspace_id, question)

    def asleep() -> None:
        if asked is not None:
            asked()
        # An answer that came before the run slept had nobody to wake.
        if later is not None and requests.state(created).status != WorkflowRequestStatus.PENDING:
            later(step.run_id, 0)

    raise NodeWaitingError(created, {**outputs, "request_id": str(created)}, then=asleep)


def _answered(step: Step, deps: StepTools, question: UUID) -> NodeResult:
    if deps.requests is None:
        raise NodeFailedError("ask_unavailable")
    state = deps.requests.state(question)
    if state.status == WorkflowRequestStatus.PENDING:
        raise NodeWaitingError(question, step.earlier)
    sent = {name: step.earlier[name] for name in ("message_ids", "message") if name in step.earlier}
    if state.status == WorkflowRequestStatus.CANCELLED:
        raise NodeFailedError(CHAT_RESTARTED, "The person started a new conversation.", outputs=sent)
    if state.status != WorkflowRequestStatus.ANSWERED:
        raise NodeFailedError("no_answer", "Nobody answered in time.", outputs=sent)
    return NodeResult({**sent, **UNANSWERED, **(state.answer or {})}, OUT)


def _send_all(step: Step, deps: StepTools, chat: str, messages: list[Any], send: Callable[[Any], str]) -> NodeResult:
    sent = [str(i) for i in step.earlier.get("message_ids", [])]
    failures = list(step.earlier.get("attempts", []))
    for message in messages[len(sent) :]:
        try:
            sent.append(send(message))
        except SendLaterError as error:
            failures.append({"at": deps.clock().isoformat(), "error": error.message})
            if len(failures) > len(deps.limits.send_retry_seconds) or deps.later is None:
                raise NodeFailedError("send_failed", error.message, outputs=_progress(sent, failures)) from error
            wait = max(deps.limits.send_retry_seconds[len(failures) - 1], error.retry_after_seconds or 0)
            kept = {**_progress(sent, failures), "retry_in_seconds": wait}
            raise NodeWaitingError(uuid4(), kept, then=partial(deps.later, step.run_id, wait)) from error
        except NodeFailedError as error:
            error.outputs = _progress(sent, failures)
            raise
    return NodeResult({"message_ids": sent, "chat": chat, "attempts": failures}, OUT)


def _draft(step: Step, deps: StepTools, *, editing: bool) -> SendDraft:
    settings = step.settings
    draft = SendDraft(
        fill(str(settings["message"]), step.scope),
        markdown=settings.get("format", "markdown") == "markdown",
        mention_everyone=settings.get("mention_everyone") is True,
        buttons=tuple(tuple(_button(step, b) for b in row) for row in settings.get("buttons") or ()),
    )
    if editing:
        return draft
    return replace(
        draft,
        files=tuple(_attached(step, deps)),
        as_photo=settings.get("file_as") == "photo",
        caption=settings.get("caption") is True,
        silent=settings.get("silent") is True,
    )


def _button(step: Step, button: Mapping[str, Any]) -> LinkButton | ValueButton:
    label = fill(str(button["text"]), step.scope)
    if not button.get("value"):
        return LinkButton(label, fill(str(button["url"]), step.scope).strip())
    value = fill(str(button["value"]), step.scope).strip()
    if not value:
        raise NodeFailedError("button_invalid", "The value of a button is empty.")
    return ValueButton(label, f"{QUESTION_CALLBACK_PREFIX if _asks(step) else MENU_CALLBACK_PREFIX}{value}")


def _asks(step: Step) -> bool:
    return step.kind is NodeType.REPLY and step.settings.get("wait") is True


def _edited(step: Step, messages: list[Any]) -> str:
    """The id of the message to change."""
    message_id = fill(str(step.settings["message_id"]), step.scope).strip()
    if not message_id:
        raise NodeFailedError("message_id_missing", "The id of the message to edit is empty.")
    if len(messages) > 1:
        raise NodeFailedError("message_too_long", "The new text does not fit in one message.")
    return message_id


def _progress(sent: list[str], failures: list[dict[str, str]]) -> dict[str, Any]:
    return {"message_ids": sent, "attempts": failures}


def _json(text: str) -> Any:
    stripped = text.strip()
    fenced = FENCE.match(stripped)
    try:
        return json.loads(fenced.group(1) if fenced else stripped)
    except ValueError:
        return None


def items_of(settings: Mapping[str, Any], scope: Scope, limit: int) -> list[Any]:
    """The For-each list. Raises `NodeFailedError` past the item limit, `VariableMissingError` without a value."""
    items = as_list(resolve(str(settings["list"]), scope))
    if len(items) > limit:
        raise NodeFailedError("too_many_items", f"The list has {len(items)} items; at most {limit} may run.")
    return items


def item_scope(scope: Scope, item: Any, index: int) -> dict[str, Any]:
    return {**scope, "item": item, "index": index}


MAIN_OUTPUTS = ("json", "structured", "answer", "text", "items")


def item_output(result: NodeResult) -> Any:
    """What one item adds to `results`: the step's main output."""
    outputs = result.outputs
    for name in ("json", "answer", "text"):
        if name in outputs:
            return outputs[name]
    return as_text(outputs)


def main_output(result: NodeResult) -> Any:
    """What a pass through a container gives: the last step's main output, with its type."""
    return next((result.outputs[name] for name in MAIN_OUTPUTS if name in result.outputs), dict(result.outputs))


type RunnerMap = Mapping[tuple[NodeType, int], Callable[[Step, StepTools], NodeResult]]


def register_runners(*families: RunnerMap) -> RunnerMap:
    """Fail at startup instead of silently replacing handlers across node families."""
    runners: dict[tuple[NodeType, int], Callable[[Step, StepTools], NodeResult]] = {}
    for family in families:
        for key, runner in family.items():
            if key in runners:
                raise ValueError(f"Duplicate workflow runner {key}")
            runners[key] = runner
    return runners


RUNNERS = register_runners(
    TRANSFORM_RUNNERS,
    CONTROL_RUNNERS,
    RESOURCE_RUNNERS,
    SERVICE_RUNNERS,
    {
        (NodeType.FILTER, 1): _filter,
        (NodeType.START, 1): _start,
        (NodeType.TEMPLATE, 1): _template,
        (NodeType.CONDITION, 1): _condition,
        (NodeType.END, 1): _end,
        (NodeType.LLM, 1): _llm,
        (NodeType.TOOL, 1): _tool,
        (NodeType.KNOWLEDGE, 1): _knowledge,
        (NodeType.AGENT, 1): _agent,
        (NodeType.ASK, 1): _ask,
        (NodeType.SEND, 1): _send,
        (NodeType.REPLY, 1): _reply,
    },
)
"""For-each runs in the run service, which stores each item as it ends."""


def _check_runner_keys() -> None:
    """Control nodes run in the run service. All other versions must have exactly one runner."""
    control = {(NodeType.EXECUTE_WORKFLOW, 1), (NodeType.FOR_EACH, 1), (NodeType.LOOP, 1)}
    control |= {key for key, spec in REGISTRY.items() if spec.container}
    if set(RUNNERS) != set(REGISTRY) - control:
        raise RuntimeError("Workflow node registry and execution handlers disagree")


_check_runner_keys()
