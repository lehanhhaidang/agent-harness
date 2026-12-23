"""Choosing a sandbox and the `run_code` tool (spec P3-05, items 2-4 and 7)."""

from dataclasses import dataclass, field, replace
from uuid import uuid4

import pytest

from adapters.crypto.credential_cipher import AesGcmCredentialCipher
from enums.accounts import WorkspaceRole
from enums.providers import FieldType
from enums.sandbox import SandboxErrorCode
from libs.caller import AccountId, AdminCaller, WorkspaceId
from providers.registry import SandboxCatalog
from providers.tool.code import CodeToolPlugin
from services.providers.contracts import (
    ConnectionCheck,
    CredentialsNotConfiguredError,
    CredentialValues,
    FormField,
    InvalidCredentialsInputError,
)
from services.providers.credentials import mask_secret
from services.sandbox.contracts import (
    InvalidSandboxSettingsError,
    RunResult,
    SandboxLimits,
    SandboxManifest,
    SandboxRun,
    SandboxSettings,
    UnknownSandboxProviderError,
)
from services.sandbox.service import CodeSandboxService
from tests.fakes.providers import InMemoryCredentialStore
from tests.fakes.tools import context, invocation

KEY = "e2b-key-1234567890"
CLOUD = SandboxManifest(
    name="cloud",
    label="Cloud",
    description="Needs a key.",
    credential_schema=(FormField(name="api_key", label="API key", type=FieldType.SECRET, required=True),),
    supports_internet=True,
)


@dataclass
class FakeSandbox:
    manifest: SandboxManifest
    result: RunResult = RunResult(stdout="hi\n")
    runs: list[SandboxRun] = field(default_factory=list)

    def run(self, run: SandboxRun) -> RunResult:
        self.runs.append(run)
        return self.result

    def check_connection(self, credentials: CredentialValues) -> ConnectionCheck:
        return ConnectionCheck(ok=credentials.get("api_key", KEY) == KEY)


class MemorySettings:
    def __init__(self) -> None:
        self.rows: dict[WorkspaceId, SandboxSettings] = {}

    def get(self, workspace_id: WorkspaceId) -> SandboxSettings | None:
        return self.rows.get(workspace_id)

    def save(self, workspace_id: WorkspaceId, settings: SandboxSettings) -> None:
        self.rows[workspace_id] = settings


@pytest.fixture
def builtin() -> FakeSandbox:
    return FakeSandbox(SandboxManifest(name="monty", label="Monty", description="Built in."))


@pytest.fixture
def cloud() -> FakeSandbox:
    return FakeSandbox(CLOUD)


@pytest.fixture
def service(builtin, cloud) -> CodeSandboxService:
    return CodeSandboxService(
        catalog=SandboxCatalog([builtin, cloud]),
        store=MemorySettings(),
        credentials=InMemoryCredentialStore(),
        cipher=AesGcmCredentialCipher(b"s" * 32),
        ceilings=SandboxLimits(timeout_seconds=25, memory_mb=512, output_chars=100_000),
    )


def admin() -> AdminCaller:
    return AdminCaller(AccountId(uuid4()), WorkspaceId(uuid4()), WorkspaceRole.ADMIN)


def test_the_built_in_sandbox_is_the_default_with_the_suggested_limits(service, builtin) -> None:
    caller = admin()

    assert service.run(caller.workspace_id, "1").stdout == "hi\n"
    [run] = builtin.runs
    assert run.limits == SandboxLimits(timeout_seconds=10, memory_mb=256, output_chars=20_000)
    assert not run.internet_access


def test_choosing_a_provider_stores_its_key_encrypted_and_uses_it(service, cloud) -> None:
    caller = admin()
    settings = SandboxSettings("cloud", SandboxLimits(5, 128, 1_000), internet_access=True)

    view = service.save(caller, settings, {"api_key": KEY})

    [_, chosen] = view.providers
    assert chosen.credentials == {"api_key": mask_secret(KEY)}
    assert KEY not in str(service.credentials.rows)
    service.run(caller.workspace_id, "print(1)")
    assert cloud.runs == [SandboxRun("print(1)", settings.limits, {"api_key": KEY}, internet_access=True)]
    service.save(caller, replace(settings, internet_access=False), {"api_key": mask_secret(KEY)})
    assert service.check(caller, "cloud", None).ok


def test_invalid_choices_are_refused(service) -> None:
    caller = admin()
    for settings in (
        SandboxSettings(limits=SandboxLimits(timeout_seconds=26)),
        SandboxSettings(limits=SandboxLimits(memory_mb=0)),
        SandboxSettings(limits=SandboxLimits(output_chars=100_001)),
        SandboxSettings(internet_access=True),
    ):
        with pytest.raises(InvalidSandboxSettingsError):
            service.save(caller, settings, None)
    with pytest.raises(UnknownSandboxProviderError):
        service.save(caller, SandboxSettings("nope"), None)
    with pytest.raises(CredentialsNotConfiguredError):
        service.save(caller, SandboxSettings("cloud"), None)
    with pytest.raises(InvalidCredentialsInputError):
        service.save(caller, SandboxSettings("cloud"), {})


def test_a_lowered_ceiling_also_limits_saved_settings(service, builtin) -> None:
    caller = admin()
    service.save(caller, SandboxSettings(limits=SandboxLimits(25, 512, 100_000)), None)

    lowered = replace(service, ceilings=SandboxLimits(5, 64, 500))
    lowered.run(caller.workspace_id, "1")

    assert builtin.runs[-1].limits == SandboxLimits(5, 64, 500)


@dataclass
class FixedRunner:
    result: RunResult
    asked: list[tuple[WorkspaceId, str]] = field(default_factory=list)
    note: str = ""

    def run(self, workspace_id: WorkspaceId, code: str) -> RunResult:
        self.asked.append((workspace_id, code))
        return self.result

    def model_note(self, workspace_id: WorkspaceId) -> str:
        return self.note


def test_run_code_labels_each_part_of_the_output() -> None:
    runner, ctx = FixedRunner(RunResult(stdout="hi\n", stderr="careful\n", result="285")), context()

    outcome = CodeToolPlugin(runner).invoke(invocation("run_code", {"code": "x"}, ctx=ctx))

    assert outcome.text == "stdout:\nhi\n\nstderr:\ncareful\n\nresult:\n285"
    assert runner.asked == [(ctx.workspace_id, "x")]


@pytest.mark.parametrize("code", list(SandboxErrorCode))
def test_run_code_reports_failures_with_what_was_printed(code) -> None:
    failed = FixedRunner(RunResult(stdout="so far\n", stderr="why\n", error_code=code))

    outcome = CodeToolPlugin(failed).invoke(invocation("run_code", {"code": "x"}))

    assert outcome.error_code == code
    assert "so far" in outcome.text
    assert "why" in outcome.text


def test_run_code_without_output_or_arguments() -> None:
    silent = CodeToolPlugin(FixedRunner(RunResult()))

    assert silent.invoke(invocation("run_code", {"code": "x = 1"})).text == "The program finished without output."
    assert silent.invoke(invocation("run_code", {})).error_code == "invalid_arguments"


def test_the_model_reads_what_the_chosen_sandbox_can_run(service, builtin, cloud) -> None:
    builtin.manifest = replace(builtin.manifest, model_note="Only math exists.")
    cloud.manifest = replace(cloud.manifest, model_note="It is full Python.")
    caller = admin()
    ctx = replace(context(), workspace_id=caller.workspace_id)
    tool = CodeToolPlugin(service)

    assert tool.model_description("run_code", ctx).endswith("may be missing. Only math exists.")
    service.save(caller, SandboxSettings("cloud"), {"api_key": KEY})
    assert tool.model_description("run_code", ctx).endswith("may be missing. It is full Python.")


def test_a_sandbox_that_is_gone_leaves_the_plain_description(service) -> None:
    ctx = context()
    service.store.save(ctx.workspace_id, SandboxSettings("removed"))

    assert CodeToolPlugin(service).model_description("run_code", ctx).endswith("may be missing.")
