"""The bots people write to when they talk to a workflow (spec W10-10): what admins connect and change."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from enums.channels import ChannelName
from enums.deployments import DeploymentKind
from libs.caller import AdminCaller, AppId, DeploymentId, WorkspaceId
from services.channels.contracts import ConnectionId
from services.channels.service import ConnectionService
from services.deployments.contracts import (
    ChannelAccess,
    DeploymentNotFoundError,
    DeploymentPatch,
    DeploymentRecord,
    InvalidDeploymentKindError,
    NewChannel,
)
from services.deployments.service import DeploymentService
from services.workflows.contracts import WorkflowId
from services.workflows.service import WorkflowService

CHAT_CHANNELS = frozenset({ChannelName.TELEGRAM, ChannelName.DISCORD})
CHAT_KINDS = frozenset({DeploymentKind.CHANNEL, DeploymentKind.WIDGET, DeploymentKind.API})


class BotAgents(Protocol):
    def bots_agent(self, workspace_id: WorkspaceId, workflow_id: WorkflowId, *, create: bool = False) -> AppId | None:
        """The hidden agent of the workflow's bots; None when it has none and `create` is off. Raises
        `WorkflowNotFoundError`."""
        ...


@dataclass(frozen=True, slots=True)
class WorkflowBotService:
    agents: BotAgents
    deployments: DeploymentService
    connections: ConnectionService
    workflows: WorkflowService

    def list(self, caller: AdminCaller, workflow_id: WorkflowId) -> Sequence[DeploymentRecord]:
        app_id = self.agents.bots_agent(caller.workspace_id, workflow_id)
        found = self.deployments.list_by_app(caller, app_id) if app_id else []
        return [chat for chat in found if chat.kind in CHAT_KINDS]

    def connect(
        self, caller: AdminCaller, workflow_id: WorkflowId, connection_id: ConnectionId, access: ChannelAccess
    ) -> DeploymentRecord:
        """Raises `ConnectionNotFoundError`, `InvalidDeploymentKindError` for a chat app that is not offered yet,
        and what `DeploymentService.create_channel` raises."""
        connection = self.connections.store.get(caller.workspace_id, connection_id)
        if connection.channel not in CHAT_CHANNELS:
            raise InvalidDeploymentKindError
        app_id = self.agents.bots_agent(caller.workspace_id, workflow_id, create=True)
        assert app_id is not None
        new = NewChannel(connection.name, connection_id, access=access)
        return self.deployments.create_channel(caller, app_id, new)

    def add(self, caller: AdminCaller, workflow_id: WorkflowId, kind: DeploymentKind, name: str) -> DeploymentRecord:
        """A widget or an API for the workflow, switched off. Raises as `DeploymentService.create`."""
        if kind not in CHAT_KINDS:
            raise InvalidDeploymentKindError
        app_id = self.agents.bots_agent(caller.workspace_id, workflow_id, create=True)
        assert app_id is not None
        return self.deployments.create(caller, app_id, kind, name)

    def change(
        self, caller: AdminCaller, workflow_id: WorkflowId, bot_id: DeploymentId, patch: DeploymentPatch
    ) -> DeploymentRecord:
        """Raises `DeploymentNotFoundError`, also for a bot of another workflow or of an agent."""
        self._own(caller, workflow_id, bot_id)
        return self.deployments.update(caller, bot_id, patch)

    def remove(self, caller: AdminCaller, workflow_id: WorkflowId, bot_id: DeploymentId) -> None:
        self._own(caller, workflow_id, bot_id)
        self.deployments.delete(caller, bot_id)

    def delete_workflow(self, caller: AdminCaller, workflow_id: WorkflowId) -> None:
        """Delete the workflow, then let go of its bots. Raises as `WorkflowService.delete`."""
        bots = self.list(caller, workflow_id)
        self.workflows.delete(caller, workflow_id)
        for bot in bots:
            self.deployments.disconnect(caller, bot)

    def _own(self, caller: AdminCaller, workflow_id: WorkflowId, bot_id: DeploymentId) -> None:
        if all(bot.id != bot_id for bot in self.list(caller, workflow_id)):
            raise DeploymentNotFoundError
