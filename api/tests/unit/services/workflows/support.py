"""A run service over the real run store on in-memory SQLite, for tests about crashes and test runs."""

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from enums.workflows import RunTrigger
from libs.caller import WorkspaceId
from libs.clock import utcnow
from models import Workflow
from models.base import TypeBase
from repositories.workflows.resource_repository import SqlResourceStore
from repositories.workflows.run_repository import SqlWorkflowRunStore
from services.http_credentials.contracts import HttpAuth
from services.workflows.contracts import WorkflowId
from services.workflows.resources import Body, WebResponse
from services.workflows.run_contracts import HttpFailedError, NewRun, NodeRun, RunLimits, WorkflowRunId
from services.workflows.runs import WorkflowRunService
from services.workflows.step_contracts import StepTools


class WorkerDiedError(Exception):
    """Stands for a worker killed in the middle of a step: nothing after the raise is stored."""


@dataclass
class FakeHttp:
    """Answers JSON and counts requests. `die_after` kills the worker once a request has arrived;
    requests after `fail_after` fail without saying whether the service acted."""

    calls: list[tuple[str, str]] = field(default_factory=list)
    die_after: int | None = None
    fail_after: int | None = None

    def request(self, method: str, url: str, headers: dict[str, str], body: Body, auth: HttpAuth | None) -> WebResponse:
        del headers, body, auth
        self.calls.append((method, url))
        if self.die_after == len(self.calls):
            raise WorkerDiedError
        if self.fail_after is not None and len(self.calls) > self.fail_after:
            raise HttpFailedError("No answer.", may_have_acted=True)
        return WebResponse(200, {}, b'{"ok": true}')


class FreeLock:
    @contextmanager
    def hold(self, run_id: WorkflowRunId) -> Generator[bool]:
        del run_id
        yield True


@dataclass
class ListQueue:
    sent: list[WorkflowRunId] = field(default_factory=list)

    def enqueue(self, run_id: WorkflowRunId) -> None:
        self.sent.append(run_id)


@dataclass
class Bench:
    """One workspace with one workflow, and what its steps can reach."""

    sessions: sessionmaker[Session]
    workspace_id: WorkspaceId
    workflow_id: WorkflowId
    http: FakeHttp
    queue: ListQueue
    service: WorkflowRunService

    def queued(
        self, nodes: list[dict[str, Any]], edges: list[dict[str, Any]], trigger: RunTrigger = RunTrigger.MANUAL
    ) -> WorkflowRunId:
        graph = {"version": 1, "nodes": nodes, "edges": edges}
        return self.service.runs.create(self.workspace_id, NewRun(self.workflow_id, 1, trigger, graph, {}, None))

    def nodes(self, run_id: WorkflowRunId) -> dict[str, NodeRun]:
        return {n.key: n for n in self.service.runs.node_runs(run_id)}


def bench(**tools: Any) -> Bench:
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    TypeBase.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)
    workspace_id, http, queue = WorkspaceId(uuid4()), FakeHttp(), ListQueue()
    with sessions.begin() as session:
        workflow = Workflow(workspace_id=workspace_id, name="Orders")
        session.add(workflow)
        session.flush()
        workflow_id = WorkflowId(workflow.id)
    limits = RunLimits(max_items=50, max_working_seconds=1800, max_queued=10)
    store = SqlResourceStore(sessions)
    resources = SimpleNamespace(http=http, claim=store.claim, newer=store.newer, rows=store.rows, limits=limits)
    steps = StepTools(
        models=tools.pop("models", cast(Any, None)),
        tools=cast(Any, None),
        knowledge=cast(Any, None),
        limits=limits,
        resources=cast(Any, resources),
        replies=SqlWorkflowRunStore(sessions).reply,
        **tools,
    )
    service = WorkflowRunService(
        workflows=cast(Any, SimpleNamespace(error_handlers=lambda *_: [], due=lambda *_: [])),
        runs=SqlWorkflowRunStore(sessions),
        queue=queue,
        lock=FreeLock(),
        steps=steps,
        graph_limits=cast(Any, SimpleNamespace(max_nodes=lambda _: 50)),
        audit=cast(Any, SimpleNamespace(record=lambda _: None)),
        clock=utcnow,
        schedules=cast(Any, None),
        limiter=cast(Any, None),
        sleep=lambda _: None,
    )
    return Bench(sessions, workspace_id, workflow_id, http, queue, service)


def node(key: str, node_type: str, **settings: Any) -> dict[str, Any]:
    return {
        "version": 1,
        "key": key,
        "type": node_type,
        "title": key,
        "position": {"x": 0, "y": 0},
        "settings": settings,
    }


def chain(*nodes: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The nodes connected one after another by their `out` port."""
    edges = [{"source": a["key"], "handle": "out", "target": b["key"]} for a, b in zip(nodes, nodes[1:], strict=False)]
    return list(nodes), edges
