"""Apps as tools (spec P3-04, items 9-12): the call, loops, depth, and the answer the model gets."""

from dataclasses import dataclass, field
from uuid import uuid4

import pytest

from enums.accounts import WorkspaceRole
from enums.chat import MessageStatus
from enums.tools import ToolErrorCode, ToolSource
from libs.caller import AccountId, AdminCaller, AppId, DeploymentId, EndUserId, RoleId, WorkspaceId
from services.chat.contracts import MessageSource, NestedAnswer, NestedRun, RunId, ToolCall
from services.retrieval.contracts import Requester
from services.tools.app_tools import (
    AppToolId,
    AppToolInput,
    AppToolInvalidError,
    AppToolLimits,
    AppToolRecord,
    AppToolService,
    tool_name,
)
from services.tools.contracts import ToolContext

WORKSPACE = WorkspaceId(uuid4())
CALLER_APP = AppId(uuid4())
HR_APP = AppId(uuid4())
HR_ROLE = RoleId(uuid4())
ADMIN = AdminCaller(account_id=AccountId(uuid4()), workspace_id=WORKSPACE, role=WorkspaceRole.ADMIN)
HR = AppToolRecord(
    id=AppToolId(uuid4()),
    workspace_id=WORKSPACE,
    app_id=HR_APP,
    app_name="HR assistant",
    run_as_role_id=HR_ROLE,
    role_name="staff",
    deployment_id=DeploymentId(uuid4()),
    end_user_id=EndUserId(uuid4()),
    name="app__hr",
    label="HR",
    description="Ask the HR policy assistant.",
)


class OneToolStore:
    def __init__(self, *records: AppToolRecord) -> None:
        self.records = list(records)
        self.created: list[tuple[str, AppToolInput, str]] = []

    def list(self, workspace_id: WorkspaceId) -> list[AppToolRecord]:
        return [r for r in self.records if r.workspace_id == workspace_id]

    def get(self, workspace_id: WorkspaceId, tool_id: AppToolId) -> AppToolRecord:
        return next(r for r in self.records if r.id == tool_id)

    def create(self, workspace_id: WorkspaceId, name: str, data: AppToolInput, code: str) -> AppToolRecord:
        self.created.append((name, data, code))
        return HR

    def update(self, workspace_id: WorkspaceId, tool_id: AppToolId, name: str, data: AppToolInput) -> AppToolRecord:
        return HR

    def delete(self, workspace_id: WorkspaceId, tool_id: AppToolId) -> None:
        self.records = [r for r in self.records if r.id != tool_id]


@dataclass
class FakeChat:
    chain: tuple[AppId, ...] = (CALLER_APP,)
    answer: NestedAnswer | None = None
    requests: list[NestedRun] = field(default_factory=list)

    def app_chain(self, run_id: RunId) -> tuple[AppId, ...]:
        return self.chain

    def run_nested(self, request: NestedRun) -> NestedAnswer:
        self.requests.append(request)
        return self.answer or NestedAnswer(
            run_id=RunId(uuid4()),
            status=MessageStatus.SUCCEEDED,
            answer="Staff get 12 days.",
            error_code=None,
            sources=(),
        )


def source(name: str, page: int | None) -> MessageSource:
    return MessageSource(
        position=1,
        knowledge_base_id=uuid4(),
        document_id=uuid4(),
        document_name=name,
        segment_id=uuid4(),
        page=page,
        score=0.9,
        content="secret paragraph",
    )


def context(roles: tuple[RoleId, ...] = (RoleId(uuid4()),)) -> ToolContext:
    return ToolContext(workspace_id=WORKSPACE, app_id=CALLER_APP, requester=Requester(role_ids=roles), run_id=uuid4())


def service(chat: FakeChat, max_depth: int = 2, timeout_seconds: float = 300.0) -> AppToolService:
    limits = AppToolLimits(max_depth=max_depth, timeout_seconds=timeout_seconds)
    return AppToolService(store=OneToolStore(HR), chat=chat, new_code=lambda: "code-1", limits=limits)


def call(tool: AppToolService, arguments: dict, ctx: ToolContext | None = None):
    run_tool = tool.run_tool("app__hr", ctx or context())
    assert run_tool is not None
    return run_tool.invoke(ToolCall(call_id="c1", arguments=arguments))


def test_the_tool_takes_one_question_and_tells_the_model_to_make_it_self_contained() -> None:
    run_tool = service(FakeChat(), timeout_seconds=120).run_tool("app__hr", context())

    assert run_tool is not None
    assert run_tool.parameters["required"] == ["question"]
    assert run_tool.description.startswith("Ask the HR policy assistant.")
    assert "stands on its own" in run_tool.description
    assert run_tool.timeout_seconds == 120


def test_a_call_runs_the_app_as_the_chosen_role_with_only_the_question() -> None:
    chat = FakeChat()
    ctx = context(roles=(RoleId(uuid4()),))

    outcome = call(service(chat), {"question": "How many leave days do staff get?"}, ctx)

    [request] = chat.requests
    assert (request.role, request.role_ids, request.question) == (
        "staff",
        (HR_ROLE,),
        "How many leave days do staff get?",
    )
    assert request.owner.app_id == HR_APP
    assert request.owner.deployment_id == HR.deployment_id
    assert request.parent_run_id == ctx.run_id
    assert outcome.text == "Staff get 12 days."


def test_the_answer_lists_source_titles_without_their_content() -> None:
    answer = NestedAnswer(
        run_id=RunId(uuid4()),
        status=MessageStatus.SUCCEEDED,
        answer="12 days.",
        error_code=None,
        sources=(source("Handbook", 3), source("Handbook", 3), source("Leave FAQ", None)),
    )

    outcome = call(service(FakeChat(answer=answer)), {"question": "Leave days?"})

    assert outcome.text == "12 days.\n\nSources:\n1. Handbook, page 3\n2. Leave FAQ"
    assert "secret paragraph" not in outcome.text


def test_a_failed_nested_run_is_a_tool_error() -> None:
    failed = NestedAnswer(
        run_id=RunId(uuid4()), status=MessageStatus.FAILED, answer="", error_code="not_configured", sources=()
    )

    outcome = call(service(FakeChat(answer=failed)), {"question": "Leave?"})

    assert outcome.error_code == ToolErrorCode.APP_TOOL_FAILED
    assert "not_configured" in outcome.text


def test_an_app_already_in_the_chain_cannot_be_called_again() -> None:
    chat = FakeChat(chain=(CALLER_APP, HR_APP))

    outcome = call(service(chat), {"question": "Leave?"})

    assert outcome.error_code == ToolErrorCode.APP_TOOL_LOOP
    assert chat.requests == []


def test_calls_cannot_nest_deeper_than_the_limit() -> None:
    two_deep = FakeChat(chain=(CALLER_APP, AppId(uuid4())))
    three_deep = FakeChat(chain=(CALLER_APP, AppId(uuid4()), AppId(uuid4())))

    allowed = call(service(two_deep, max_depth=2), {"question": "Leave?"})
    refused = call(service(three_deep, max_depth=2), {"question": "Leave?"})

    assert allowed.error_code is None
    assert refused.error_code == ToolErrorCode.APP_TOOL_DEPTH_EXCEEDED
    assert three_deep.requests == []


@pytest.mark.parametrize(
    "arguments", [{}, {"question": "  "}, {"question": "x", "role": "admin"}, {"question": "x" * 4001}]
)
def test_anything_but_one_question_is_invalid(arguments) -> None:
    chat = FakeChat()

    outcome = call(service(chat), arguments)

    assert outcome.error_code == ToolErrorCode.INVALID_ARGUMENTS
    assert chat.requests == []


def test_unknown_names_are_not_app_tools_and_definitions_list_them() -> None:
    tools = service(FakeChat())

    assert tools.run_tool("app__other", context()) is None
    [definition] = tools.definitions(WORKSPACE)
    assert (definition.name, definition.source) == ("app__hr", ToolSource.APP)


def test_creating_names_the_tool_and_requires_a_description() -> None:
    store = OneToolStore()
    tools = AppToolService(store=store, chat=FakeChat(), new_code=lambda: "code-1")
    data = AppToolInput(app_id=HR_APP, run_as_role_id=HR_ROLE, label="HR Policy!", description="Ask HR.")

    tools.create(ADMIN, data)

    assert store.created == [("app__hr_policy", data, "code-1")]
    assert tool_name("Hỏi đáp nhân sự") == "app__hoi_dap_nhan_su"
    assert tool_name("人事助手").startswith("app__t_")
    with pytest.raises(AppToolInvalidError):
        tools.create(ADMIN, AppToolInput(HR_APP, HR_ROLE, "HR", " "))
