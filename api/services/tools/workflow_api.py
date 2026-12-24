"""Workflows an API key may call, over `/v1` or MCP (spec W10-09).

Invariants:
- A key reaches only the workflows its deployment lists, and none until an admin lists one.
- Who calls comes from the admitted key (`ApiCaller`), never from the inputs.
- A run is read only by the end user who started it, through the same deployment.
- One idempotency key of one caller starts at most one run of a workflow.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import uuid5

from enums.workflows import RunTrigger, WorkflowRunStatus
from libs.caller import AdminCaller, DeploymentId, WorkspaceId
from services.api_keys.service import ApiCaller
from services.chat.contracts import Owner
from services.tools.workflow_tools import NO_ARGUMENTS, WorkflowToolId, WorkflowToolRecord
from services.workflows.contracts import WorkflowId, WorkflowNotFoundError, WorkflowsError
from services.workflows.run_contracts import (
    TERMINAL,
    ClientRun,
    ClientStart,
    RunNotFoundError,
    WorkflowRunId,
)

FAILED_TEXT = "The workflow failed."
STOPPED_TEXT = "The workflow was stopped before it finished."


class IdempotencyKeyReusedError(WorkflowsError):
    message = "This idempotency key was already used with other inputs."


class WorkflowListStore(Protocol):
    """The workflows each `api` deployment lists. Every method is scoped to one workspace and raises
    `DeploymentNotFoundError` or `InvalidDeploymentKindError` for a deployment that has no such list."""

    def listed(self, workspace_id: WorkspaceId, deployment_id: DeploymentId) -> list[WorkflowToolRecord]: ...

    def replace(
        self, workspace_id: WorkspaceId, deployment_id: DeploymentId, tool_ids: Sequence[WorkflowToolId]
    ) -> None:
        """Raises `WorkflowToolNotFoundError` when an id is not a workflow tool of the workspace."""
        ...


class ClientRuns(Protocol):
    def start_for_client(self, start: ClientStart) -> WorkflowRunId: ...

    def client_run(self, workspace_id: WorkspaceId, run_id: WorkflowRunId) -> ClientRun | None: ...


class MessageLimits(Protocol):
    def check_message(self, owner: Owner, *, api_key_id: Any = None) -> None: ...


@dataclass(frozen=True, slots=True)
class OfferedWorkflow:
    name: str
    label: str
    description: str
    inputs: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class CallRequest:
    name: str
    inputs: Mapping[str, Any]
    trigger: RunTrigger
    idempotency_key: str | None = None


@dataclass(frozen=True, slots=True)
class CallState:
    """A run as its caller may see it."""

    run_id: WorkflowRunId
    status: WorkflowRunStatus
    outputs: Mapping[str, Any]
    error: tuple[str, str] | None
    """Code and message, once the run failed or was stopped."""

    @property
    def ended(self) -> bool:
        return self.status in TERMINAL


@dataclass(frozen=True, slots=True)
class WorkflowApiService:
    store: WorkflowListStore
    runs: ClientRuns
    limits: MessageLimits

    # ---------- admins ----------

    def listed(self, caller: AdminCaller, deployment_id: DeploymentId) -> list[WorkflowToolId]:
        return [record.id for record in self.store.listed(caller.workspace_id, deployment_id)]

    def replace(
        self, caller: AdminCaller, deployment_id: DeploymentId, tool_ids: Sequence[WorkflowToolId]
    ) -> list[WorkflowToolId]:
        self.store.replace(caller.workspace_id, deployment_id, tool_ids)
        return self.listed(caller, deployment_id)

    # ---------- callers with a key ----------

    def offered(self, api: ApiCaller) -> list[OfferedWorkflow]:
        """What the key can start now: listed, published, and on."""
        return [
            OfferedWorkflow(r.name, r.label, r.description, r.inputs or NO_ARGUMENTS)
            for r in self._listed(api)
            if r.ready
        ]

    def start(self, api: ApiCaller, request: CallRequest) -> WorkflowRunId:
        """Raises `WorkflowNotFoundError`, `WorkflowOffError`, `InvalidInputsError`, `TooManyRunsError`,
        `IdempotencyKeyReusedError`, or `RateLimitedError`."""
        record = next((r for r in self._listed(api) if r.name == request.name), None)
        if record is None:
            raise WorkflowNotFoundError
        caller = api.caller
        self.limits.check_message(
            Owner(
                workspace_id=caller.workspace_id,
                app_id=caller.app_id,
                deployment_id=caller.deployment_id,
                end_user_id=caller.end_user_id,
            ),
            api_key_id=api.api_key_id,
        )
        digest = _digest(request.inputs)
        run_id = self.runs.start_for_client(
            ClientStart(
                workspace_id=caller.workspace_id,
                workflow_id=record.workflow_id,
                trigger=request.trigger,
                reserved_id=_reserved(record.workflow_id, api, request.idempotency_key),
                inputs=request.inputs,
                caller={
                    "agent_id": None,
                    "user_id": caller.attributes.get("id"),
                    "attributes": dict(caller.attributes),
                },
                client={**_client(api), "inputs": digest},
            )
        )
        if request.idempotency_key is not None:
            found = self.runs.client_run(caller.workspace_id, run_id)
            if found is not None and found.client.get("inputs") != digest:
                raise IdempotencyKeyReusedError
        return run_id

    def state(self, api: ApiCaller, run_id: WorkflowRunId) -> CallState:
        """Raises `RunNotFoundError`, also for a run someone else started."""
        found = self.runs.client_run(api.caller.workspace_id, run_id)
        if found is None or any(found.client.get(name) != value for name, value in _client(api).items()):
            raise RunNotFoundError
        error = None
        if found.status is WorkflowRunStatus.STOPPED:
            error = ("workflow_stopped", STOPPED_TEXT)
        elif found.status in TERMINAL and found.status is not WorkflowRunStatus.SUCCEEDED:
            error = ("workflow_failed", found.message or FAILED_TEXT)
        return CallState(run_id, found.status, found.outputs, error)

    def ended(self, api: ApiCaller, run_id: WorkflowRunId) -> CallState | None:
        """The state once the run ended; None before. For `wait_for_reply`."""
        state = self.state(api, run_id)
        return state if state.ended else None

    def _listed(self, api: ApiCaller) -> list[WorkflowToolRecord]:
        return self.store.listed(api.caller.workspace_id, api.caller.deployment_id)


def _client(api: ApiCaller) -> dict[str, str]:
    """Whose run it is. The key is left out, so that a rotated key still reads its users' runs."""
    return {"deployment_id": str(api.caller.deployment_id), "end_user_id": str(api.caller.end_user_id)}


def _reserved(workflow_id: WorkflowId, api: ApiCaller, key: str | None) -> WorkflowRunId | None:
    if key is None:
        return None
    return WorkflowRunId(uuid5(workflow_id, f"api/{api.caller.deployment_id}/{api.caller.end_user_id}/{key}"))


def _digest(inputs: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(inputs, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
