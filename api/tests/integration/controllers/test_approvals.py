"""Approval end to end (spec P3-07): real PostgreSQL and Redis, a scripted model, and the native `calculate` tool.

Queued resumes are held back until a test runs them, as a worker would.
"""

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field, replace
from datetime import timedelta
from threading import Timer
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from adapters.agent_runtime.pydantic_ai_runner import PydanticAIChatRunner
from extensions.application_services import ApplicationServices
from libs.clock import utcnow
from libs.outbound_http import GuardedOutboundHttp, OutboundPolicy
from services.chat.contracts import RunId, ToolOutcome
from services.chat.service import ChatRunService
from tests.integration.controllers.test_v1_api import api_deployment, bearer, create_key, sign_in
from tests.integration.controllers.test_widget_chat import InlineQueue, ready_app, sse


@dataclass
class HeldResumes:
    queued: list[RunId] = field(default_factory=list)

    def enqueue_resume(self, run_id: RunId) -> None:
        self.queued.append(run_id)


class WorkerDiedError(BaseException):
    """Like a killed process: no handler of the application sees it."""


class World:
    """An app whose `calculate` tool needs approval, chatted with through a `/v1` key. Its widget lets no visitor in
    without signing in, so its users may confirm calls themselves."""

    def __init__(self, client: TestClient, calls: int = 1, **policy: Any) -> None:
        self.client = client
        self.app = ready_app(client)
        self.csrf = sign_in(client)
        widget = next(d for d in client.get(f"/console/api/apps/{self.app['id']}/deployments").json())
        client.patch(f"/console/api/deployments/{widget['id']}", json={"anonymous_enabled": False}, headers=self.csrf)
        prompt = f"/console/api/apps/{self.app['id']}/prompt"
        client.put(f"{prompt}/draft", json={"content": "You calculate."}, headers=self.csrf)
        client.post(f"{prompt}/publish", headers=self.csrf)
        self.tools = f"/console/api/apps/{self.app['id']}/tools"
        self._post(self.tools, {"tool": "calculate", "policy": {"mode": "approval"}, **policy})
        deployment = api_deployment(client, self.app, self.csrf)
        key = create_key(client, deployment, self.csrf, name="Bot", identity_mode="server_key")
        self.key = bearer(key)
        self.resumes = HeldResumes()
        self.told: list[list[str]] = []
        """What the model read from its tools, per request after the first."""
        self._install(calls)

    @property
    def services(self) -> ApplicationServices:
        return self.client.app.state.services  # pyrefly: ignore[missing-attribute]

    def _install(self, calls: int) -> None:
        async def stream(messages: list[ModelMessage], _: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
            returns = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
            if not returns:
                yield "Let me calculate. "
                yield {
                    n: DeltaToolCall("calculate", json_args=f'{{"expression": "6 * {7 + n}"}}', tool_call_id=f"c{n}")
                    for n in range(calls)
                }
                return
            self.told.append([str(p.content) for p in returns])
            yield "Done."

        runner = PydanticAIChatRunner(
            lambda *_: FunctionModel(stream_function=stream), GuardedOutboundHttp(OutboundPolicy())
        )
        approvals = replace(self.services.approvals, queue=self.resumes)
        worker = replace(self.services.chat_runs, model=runner, pauses=approvals)
        chat = replace(self.services.chat, queue=InlineQueue(worker), pauses=approvals)
        self.client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
            self.services, chat=chat, chat_runs=worker, approvals=approvals
        )

    def _post(self, path: str, body: dict) -> dict:
        response = self.client.post(path, json=body, headers=self.csrf)
        assert response.status_code == 201, response.text
        return response.json()

    def ask(self, user: str = "an") -> dict:
        body = {"query": "How much?", "external_user_id": user}
        response = self.client.post("/v1/chat/messages", json=body, headers=self.key)
        assert response.status_code == 200, response.text
        return response.json()

    def run(self, run_id: str, user: str = "an") -> dict:
        return self.client.get(f"/v1/runs/{run_id}?external_user_id={user}", headers=self.key).json()

    def events(self, run_id: str, after: str | None = None) -> list[tuple[str | None, str, dict]]:
        headers = {**self.key, **({"Last-Event-ID": after} if after else {})}
        text = self.client.get(f"/v1/runs/{run_id}/events?external_user_id=an", headers=headers).text
        return [frame for frame in sse(text) if frame[1] != "ping"]

    def inbox(self, status: str = "pending") -> dict:
        return self.client.get(f"/console/api/approvals?status={status}").json()

    def decide(self, request_id: str, decision: str, **body: Any):
        path = f"/console/api/approvals/{request_id}/decision"
        return self.client.post(path, json={"decision": decision, **body}, headers=self.csrf)

    def confirm(self, run_id: str, request_id: str, decision: str, user: str = "an"):
        path = f"/v1/runs/{run_id}/approvals/{request_id}?external_user_id={user}"
        return self.client.post(path, json={"decision": decision}, headers=self.key)

    def work(self) -> None:
        """What workers do with the queued resumes."""
        while self.resumes.queued:
            assert self.services.chat_runs.resume(self.resumes.queued.pop(0))

    def at(self, later: timedelta) -> None:
        approvals = replace(self.services.approvals, clock=lambda: utcnow() + later)
        worker = replace(self.services.chat_runs, pauses=approvals)
        self.client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
            self.services, approvals=approvals, chat_runs=worker
        )

    def audit(self, **query: str) -> list[dict]:
        return self.client.get("/console/api/audit-events", params=query).json()

    def actions(self, run_id: str) -> list[str]:
        return [event["action"] for event in reversed(self.audit(run_id=run_id))]


def test_an_admin_approves_and_the_same_run_continues(client: TestClient) -> None:
    world = World(client)

    waiting = world.ask()
    assert (waiting["status"], waiting["answer"]) == ("waiting", "Let me calculate. ")
    [asked] = waiting["input_required"]
    assert (asked["tool"], asked["approver"], asked["arguments"]) == ("calculate", "admin", None)
    assert world.run(waiting["run_id"])["input_required"] == [asked]

    listed = world.inbox()
    [request] = listed["approvals"]
    assert listed["pending"] == 1
    assert (request["id"], request["arguments"]) == (asked["request_id"], {"expression": "6 * 7"})
    assert (request["app_name"], request["user_subject"]) == ("Support", "external:an")
    assert request["recent"] == [{"query": "How much?", "answer": "Let me calculate. "}]

    assert world.decide(request["id"], "approve").json()["status"] == "approved"
    assert world.resumes.queued == [UUID(waiting["run_id"])]
    world.work()

    done = world.run(waiting["run_id"])
    assert (done["status"], done["answer"]) == ("succeeded", "Let me calculate. Done.")
    assert [(c["tool"], c["status"]) for c in done["tool_calls"]] == [("calculate", "succeeded")]
    assert "42" in world.told[0][0]
    assert world.actions(waiting["run_id"]) == [
        "approval.requested",
        "approval.approved",
        "tool_call.allowed",
        "tool_call.succeeded",
    ]
    assert world.inbox()["pending"] == 0
    [decided] = world.inbox("decided")["approvals"]
    assert decided["decided_by"].startswith("account:")


def test_the_stream_pauses_at_the_request_and_continues_after_it(client: TestClient) -> None:
    world = World(client)
    waiting = world.ask()

    first = world.events(waiting["run_id"])
    assert [event for _, event, _ in first] == ["run_started", "text_delta", "input_required"]
    world.decide(first[-1][2]["requests"][0]["request_id"], "approve")
    world.work()

    rest = world.events(waiting["run_id"], after=first[-1][0])
    assert [event for _, event, _ in rest] == ["tool_call_started", "tool_call_finished", "text_delta", "message_end"]


def test_a_rejection_reaches_the_model_with_its_reason_and_the_tool_never_runs(client: TestClient) -> None:
    world = World(client)
    waiting = world.ask()

    world.decide(waiting["input_required"][0]["request_id"], "reject", reason="Not today.")
    world.work()

    assert world.told == [["The administrator did not approve this action. Reason: Not today."]]
    done = world.run(waiting["run_id"])
    [call] = done["tool_calls"]
    assert (done["status"], call["status"], call["refusal"]) == ("succeeded", "failed", "rejected")
    assert world.actions(waiting["run_id"]) == ["approval.requested", "approval.rejected"]


def test_only_the_first_decision_counts(client: TestClient) -> None:
    world = World(client)
    request_id = world.ask()["input_required"][0]["request_id"]

    world.decide(request_id, "reject")
    late = world.decide(request_id, "approve")

    assert (late.status_code, late.json()["code"], late.json()["status"]) == (409, "already_decided", "rejected")
    assert len(world.resumes.queued) == 1
    assert world.decide("00000000-0000-0000-0000-000000000001", "approve").json()["code"] == "approval_not_found"


def test_a_run_with_several_requests_continues_after_the_last_one(client: TestClient) -> None:
    world = World(client, calls=2)
    waiting = world.ask()
    first, second = (r["request_id"] for r in waiting["input_required"])

    world.decide(first, "approve")
    assert world.resumes.queued == []
    assert world.services.chat_runs.resume(RunId(UUID(waiting["run_id"])))
    assert world.run(waiting["run_id"])["status"] == "waiting"
    world.decide(second, "reject")
    world.work()

    assert [("42" in text, "did not approve" in text) for text in world.told[0]] == [(True, False), (False, True)]


# ---------- the end user decides ----------


def test_only_the_runs_own_user_confirms(client: TestClient) -> None:
    world = World(client, approver="end_user")
    waiting = world.ask()
    [asked] = waiting["input_required"]
    assert (asked["approver"], asked["arguments"]) == ("end_user", {"expression": "6 * 7"})

    assert world.inbox() == {"approvals": [], "pending": 0}
    assert world.decide(asked["request_id"], "approve").json()["code"] == "not_approver"
    assert world.confirm(waiting["run_id"], asked["request_id"], "approve", user="binh").status_code == 404
    confirmed = world.confirm(waiting["run_id"], asked["request_id"], "approve")
    assert confirmed.json() == {"request_id": asked["request_id"], "status": "approved"}
    world.work()

    assert world.run(waiting["run_id"])["status"] == "succeeded"
    [event] = world.audit(action="approval.approved")
    assert event["actor"] == "end_user"


def test_the_end_user_cannot_decide_for_the_admin(client: TestClient) -> None:
    world = World(client)
    waiting = world.ask()

    refused = world.confirm(waiting["run_id"], waiting["input_required"][0]["request_id"], "approve")

    assert (refused.status_code, refused.json()["code"]) == (403, "not_approver")
    assert world.run(waiting["run_id"])["status"] == "waiting"


# ---------- timeouts ----------


@pytest.mark.parametrize(
    ("policy", "told", "outcome"),
    [
        ({}, "Nobody approved this action in time. It was not done.", "rejected"),
        ({"on_approval_timeout": "approve"}, "42", "approved"),
    ],
)
def test_an_undecided_request_gets_the_outcome_the_admin_chose(client: TestClient, policy, told, outcome) -> None:
    world = World(client, approval_timeout_seconds=600, **policy)
    waiting = world.ask()

    world.at(timedelta(seconds=590))
    assert world.services.approvals.expire_due() == []
    world.at(timedelta(seconds=610))
    assert world.services.approvals.expire_due() == [UUID(waiting["run_id"])]
    assert world.services.approvals.expire_due() == []
    world.work()

    assert told in world.told[0][0]
    [expired] = world.audit(action="approval.expired")
    assert (expired["actor"], expired["details"]["outcome"]) == ("system", outcome)


def test_a_decision_after_the_deadline_is_too_late_even_before_the_next_check(client: TestClient) -> None:
    world = World(client, approval_timeout_seconds=600)
    waiting = world.ask()

    world.at(timedelta(seconds=601))
    late = world.decide(waiting["input_required"][0]["request_id"], "approve")

    assert (late.status_code, late.json()["status"], late.json()["expired"]) == (409, "rejected", True)
    assert world.resumes.queued == [UUID(waiting["run_id"])]


# ---------- leaving ----------


def test_stopping_a_waiting_run_cancels_its_requests(client: TestClient) -> None:
    world = World(client)
    waiting = world.ask()
    run_id, request_id = waiting["run_id"], waiting["input_required"][0]["request_id"]

    client.post(f"/v1/runs/{run_id}/stop?external_user_id=an", headers=world.key)

    assert (world.run(run_id)["status"], world.run(run_id)["input_required"]) == ("stopped", [])
    last = world.events(run_id)[-1]
    assert world.events(run_id, after=last[0])[-1][1] == "stopped"
    assert world.decide(request_id, "approve").json()["status"] == "cancelled"
    assert world.actions(run_id) == ["approval.requested", "approval.cancelled"]


def test_deleting_the_conversation_cancels_but_keeps_the_audit_log(client: TestClient) -> None:
    world = World(client)
    waiting = world.ask()

    path = f"/v1/conversations/{waiting['conversation_id']}?external_user_id=an"
    assert client.delete(path, headers=world.key).status_code == 204

    assert world.inbox() == {"approvals": [], "pending": 0}
    assert world.actions(waiting["run_id"]) == ["approval.requested", "approval.cancelled"]
    assert world.services.approvals.expire_due() == []


# ---------- the policy changed meanwhile ----------


@pytest.mark.parametrize("change", ["detach", "disable", "block"])
def test_an_approved_call_that_is_no_longer_allowed_is_refused(client: TestClient, change: str) -> None:
    world = World(client)
    waiting = world.ask()
    changes: dict[str, Callable[[], Any]] = {
        "detach": lambda: client.delete(f"{world.tools}/calculate", headers=world.csrf),
        "disable": lambda: client.patch(f"{world.tools}/calculate", json={"enabled": False}, headers=world.csrf),
        "block": lambda: client.patch(
            f"{world.tools}/calculate", json={"policy": {"mode": "blocked"}}, headers=world.csrf
        ),
    }
    changes[change]()

    world.decide(waiting["input_required"][0]["request_id"], "approve")
    world.work()

    assert "no longer allowed" in world.told[0][0]
    assert "tool_call.allowed" not in world.actions(waiting["run_id"])


# ---------- crashes and duplicates ----------


def test_a_duplicate_resume_does_nothing(client: TestClient) -> None:
    world = World(client)
    waiting = world.ask()
    world.decide(waiting["input_required"][0]["request_id"], "approve")
    world.work()

    assert world.services.chat_runs.resume(RunId(UUID(waiting["run_id"])))

    assert len(world.told) == 1
    assert world.actions(waiting["run_id"]).count("tool_call.allowed") == 1


def test_a_second_worker_waits_while_the_first_holds_the_run(client: TestClient) -> None:
    world = World(client)
    run_id = RunId(UUID(world.ask()["run_id"]))
    worker = world.services.chat_runs
    assert worker.lock is not None

    with worker.lock.hold(run_id) as held:
        assert held
        assert not worker.resume(run_id)
    assert worker.resume(run_id)


def dying(worker: ChatRunService, *, after_the_call: bool) -> ChatRunService:
    """`worker`, killed while its first tool call runs or right after the call was recorded."""
    toolsets: Any = worker.toolsets
    ledger = toolsets.ledger

    class DyingStore:
        def __getattr__(self, name: str) -> Any:
            return getattr(ledger.store, name)

        def finish(self, call: Any, outcome: ToolOutcome) -> None:
            if after_the_call:
                ledger.store.finish(call, outcome)
            raise WorkerDiedError

    return replace(worker, toolsets=replace(toolsets, ledger=replace(ledger, store=DyingStore())))


@pytest.mark.parametrize(
    ("after_the_call", "told", "last"),
    [
        (False, "may or may not have happened", "tool_call.outcome_unknown"),
        (True, "42", "tool_call.succeeded"),
    ],
)
def test_a_worker_that_dies_while_resuming_never_causes_a_second_call(
    client: TestClient, after_the_call, told, last
) -> None:
    world = World(client)
    waiting = world.ask()
    run_id = RunId(UUID(waiting["run_id"]))
    world.decide(waiting["input_required"][0]["request_id"], "approve")
    with pytest.raises(BaseException):  # noqa: B017, PT011 - the simulated death, possibly wrapped in a group
        dying(world.services.chat_runs, after_the_call=after_the_call).resume(run_id)
    assert world.run(waiting["run_id"])["status"] == "running"

    world.work()

    done = world.run(waiting["run_id"])
    assert (done["status"], done["answer"]) == ("succeeded", "Let me calculate. Done.")
    assert told in world.told[0][0]
    assert world.actions(waiting["run_id"]).count("tool_call.allowed") == 1
    assert world.actions(waiting["run_id"])[-1] == last


def test_a_resume_that_got_lost_is_queued_again(client: TestClient) -> None:
    world = World(client)
    waiting = world.ask()
    world.decide(waiting["input_required"][0]["request_id"], "approve")
    world.resumes.queued.clear()

    world.at(timedelta(minutes=5))
    assert world.services.approvals.expire_due() == []
    world.at(timedelta(minutes=11))
    world.services.approvals.expire_due()
    world.work()

    assert world.run(waiting["run_id"])["status"] == "succeeded"


# ---------- access and the audit log ----------


def test_configuration_is_audited_without_setting_values_and_pages_backwards(client: TestClient) -> None:
    world = World(client)
    settings = {"allowed_hosts": "api.example.com", "headers": "X-Key: 1234567890"}
    client.post(world.tools, json={"tool": "http_request", "settings": settings}, headers=world.csrf)
    client.delete(f"{world.tools}/http_request", headers=world.csrf)

    events = world.audit(tool="http_request")
    assert [e["action"] for e in events] == ["config.tool_detached", "config.tool_attached"]
    assert events[1]["details"]["changed"] == ["settings"]
    assert "1234567890" not in str(events)
    [older] = world.audit(tool="http_request", before=events[0]["id"])
    assert older["id"] == events[1]["id"]


def test_the_inbox_and_the_log_need_an_admin(client: TestClient) -> None:
    for path in ("/console/api/approvals", "/console/api/audit-events"):
        assert client.get(path).status_code == 401


def test_timeouts_are_bounded_by_the_operator(client: TestClient) -> None:
    world = World(client)
    for seconds in (30, 8 * 24 * 3600):
        answer = client.patch(
            f"{world.tools}/calculate", json={"approval_timeout_seconds": seconds}, headers=world.csrf
        )
        assert answer.json()["code"] == "invalid_tool_policy"
    limits = client.get(world.tools).json()["limits"]
    assert (limits["admin_approval_timeout_seconds"], limits["end_user_approval_timeout_seconds"]) == (86400, 1800)


# ---------- what the chat shows (spec P3-08) ----------


def test_the_chat_gets_labels_and_what_the_arguments_mean(client: TestClient) -> None:
    world = World(client, approver="end_user", display_label="Do the math")
    waiting = world.ask()
    [asked] = waiting["input_required"]

    assert asked["label"] == "Do the math"
    assert set(asked["descriptions"]) == {"expression"}
    world.confirm(waiting["run_id"], asked["request_id"], "reject")
    world.work()

    [call] = world.run(waiting["run_id"])["tool_calls"]
    assert (call["label"], call["status"], call["refusal"]) == ("Do the math", "failed", "rejected")
    assert call["position"] == len("Let me calculate. ")
    started = next(data for _, event, data in world.events(waiting["run_id"], after="1-0") if event == "input_required")
    assert started["requests"][0]["label"] == "Do the math"


def test_an_app_may_hide_tool_activity_but_still_asks(client: TestClient) -> None:
    world = World(client)
    app = client.get(f"/console/api/apps/{world.app['id']}").json()
    client.put(f"/console/api/apps/{app['id']}", json={**app, "show_tool_activity": False}, headers=world.csrf)

    waiting = world.ask()
    asked = world.events(waiting["run_id"])[-1]
    assert asked[1] == "input_required"
    world.decide(waiting["input_required"][0]["request_id"], "approve")
    world.work()

    rest = world.events(waiting["run_id"], after=asked[0])
    assert [event for _, event, _ in rest] == ["text_delta", "message_end"]
    assert world.run(waiting["run_id"])["tool_calls"] == []


def test_a_blocking_read_returns_the_state_at_once_unless_the_run_goes_on(client: TestClient) -> None:
    world = World(client)
    waiting = world.ask()
    path = f"/v1/runs/{waiting['run_id']}?external_user_id=an&response_mode=blocking"

    assert client.get(path, headers=world.key).json()["status"] == "waiting"
    world.decide(waiting["input_required"][0]["request_id"], "approve")
    worker = Timer(0.5, world.work)
    worker.start()
    done = client.get(path, headers=world.key).json()
    worker.join()

    assert (done["status"], done["answer"]) == ("succeeded", "Let me calculate. Done.")
