"""Tool Registry rules (spec P3-02, items 1, 2, 4, 5): listing, credentials, and runnable tools."""

from dataclasses import replace
from uuid import uuid4

import pytest

from adapters.crypto.credential_cipher import AesGcmCredentialCipher
from enums.accounts import WorkspaceRole
from enums.tools import AdminToolGroup, ToolErrorCode, ToolSource
from libs.caller import AccountId, AdminCaller, WorkspaceId
from providers.registry import ToolCatalog
from services.chat.contracts import ToolCall
from services.providers.contracts import InvalidCredentialsInputError
from services.providers.credentials import mask_secret
from services.retrieval.contracts import Requester
from services.tools.contracts import (
    InvalidToolSettingsError,
    ToolCredentialsNotConfiguredError,
    UnknownToolError,
    UnknownToolPluginError,
)
from services.tools.service import ToolService
from tests.fakes.providers import InMemoryCredentialStore
from tests.fakes.tools import KEYED, OPEN, VALID_KEY, RecordingToolPlugin, context


def admin(workspace_id: WorkspaceId | None = None) -> AdminCaller:
    return AdminCaller(
        account_id=AccountId(uuid4()), workspace_id=workspace_id or WorkspaceId(uuid4()), role=WorkspaceRole.ADMIN
    )


@pytest.fixture
def keyed() -> RecordingToolPlugin:
    return RecordingToolPlugin(KEYED)


@pytest.fixture
def opened() -> RecordingToolPlugin:
    return RecordingToolPlugin(OPEN)


@pytest.fixture
def store() -> InMemoryCredentialStore:
    return InMemoryCredentialStore()


@pytest.fixture
def service(keyed, opened, store) -> ToolService:
    return ToolService(catalog=ToolCatalog([keyed, opened]), store=store, cipher=AesGcmCredentialCipher(b"t" * 32))


def test_lists_plugins_and_counts_one_without_a_credential_form_as_configured(service) -> None:
    summaries = {s.manifest.name: s.configured for s in service.list_plugins(admin())}

    assert summaries == {"keyed": False, "open": True}


def test_admin_tools_are_not_listed_on_the_tools_page(keyed, opened, store) -> None:
    admin_tools = RecordingToolPlugin(
        replace(
            OPEN, name="admin", tools=tuple(replace(t, name="overview", admin=AdminToolGroup.READ) for t in OPEN.tools)
        )
    )
    catalog = ToolCatalog([keyed, opened, admin_tools])
    service = ToolService(catalog=catalog, store=store, cipher=AesGcmCredentialCipher(b"t" * 32))

    assert {s.manifest.name for s in service.list_plugins(admin())} == {"keyed", "open"}


def test_definitions_describe_every_tool_the_same_way(service) -> None:
    [lookup, echo] = service.definitions()

    assert (lookup.name, lookup.description, lookup.source, lookup.plugin) == (
        "keyed_lookup",
        "For the model.",
        ToolSource.NATIVE,
        "keyed",
    )
    assert lookup.hints.read_only
    assert echo.hints.destructive


def test_credentials_are_encrypted_masked_and_kept_when_echoed(service, store) -> None:
    caller = admin()

    masked = service.save_credentials(caller, "keyed", {"api_key": VALID_KEY})

    assert masked.values == {"api_key": mask_secret(VALID_KEY)}
    [ciphertext] = store.rows.values()
    assert VALID_KEY not in ciphertext
    service.save_credentials(caller, "keyed", {"api_key": mask_secret(VALID_KEY)})
    assert service.check_connection(caller, "keyed").ok
    assert next(s for s in service.list_plugins(caller) if s.manifest.name == "keyed").configured


def test_credentials_stay_in_their_workspace(service) -> None:
    service.save_credentials(admin(), "keyed", {"api_key": VALID_KEY})

    with pytest.raises(ToolCredentialsNotConfiguredError):
        service.get_credentials(admin(), "keyed")


def test_missing_values_and_unknown_plugins_are_refused(service) -> None:
    with pytest.raises(InvalidCredentialsInputError):
        service.save_credentials(admin(), "keyed", {})
    with pytest.raises(UnknownToolPluginError):
        service.save_credentials(admin(), "nope", {"api_key": VALID_KEY})


def test_delete_removes_saved_credentials(service) -> None:
    caller = admin()
    service.save_credentials(caller, "keyed", {"api_key": VALID_KEY})

    service.delete_credentials(caller, "keyed")

    with pytest.raises(ToolCredentialsNotConfiguredError):
        service.get_credentials(caller, "keyed")


def test_check_uses_unsaved_values_or_refuses_without_any(service, keyed) -> None:
    caller = admin()

    assert not service.check_connection(caller, "keyed", {"api_key": "wrong-key-123456"}).ok
    with pytest.raises(ToolCredentialsNotConfiguredError):
        service.check_connection(caller, "keyed")
    assert service.check_connection(caller, "open").ok
    assert keyed.checked == [{"api_key": "wrong-key-123456"}]


def test_a_run_tool_carries_the_model_description_and_the_call(service, keyed) -> None:
    caller = admin()
    service.save_credentials(caller, "keyed", {"api_key": VALID_KEY})
    ctx = context(workspace_id=caller.workspace_id)

    tool = service.run_tool("keyed_lookup", {"mode": "b"}, ctx)
    outcome = tool.invoke(ToolCall(call_id="c7", arguments={"q": "x"}))

    assert (tool.name, tool.description) == ("keyed_lookup", "For the model.")
    assert outcome.text == "done"
    [seen] = keyed.invocations
    assert seen.call == ToolCall(call_id="c7", arguments={"q": "x"})
    assert dict(seen.credentials) == {"api_key": VALID_KEY}
    assert dict(seen.settings) == {"limit": "3", "mode": "b"}
    assert seen.context == ctx


def test_a_run_tool_takes_the_plugins_description_for_that_run(store) -> None:
    plugin = RecordingToolPlugin(OPEN, describe=lambda ctx: f"Echo for {ctx.requester.subject}.")
    service = ToolService(catalog=ToolCatalog([plugin]), store=store, cipher=AesGcmCredentialCipher(b"t" * 32))

    ctx = replace(context(), requester=Requester(subject="user-1"))
    tool = service.run_tool("open_echo", {}, ctx)

    assert tool.description == "Echo for user-1."
    assert [d.description for d in service.definitions()] == ["Echo the text."]  # the registry's stays general


def test_a_tool_without_saved_credentials_answers_credentials_missing(service, keyed) -> None:
    tool = service.run_tool("keyed_lookup", {"mode": "a"}, context())

    outcome = tool.invoke(ToolCall(call_id="c1", arguments={}))

    assert outcome.error_code == ToolErrorCode.CREDENTIALS_MISSING
    assert keyed.invocations == []


def test_invalid_settings_and_unknown_tools_are_refused(service) -> None:
    with pytest.raises(InvalidToolSettingsError):
        service.run_tool("keyed_lookup", {"mode": "c"}, context())
    with pytest.raises(UnknownToolError):
        service.run_tool("missing", {}, context())


def test_the_catalog_refuses_duplicate_plugin_and_tool_names(keyed) -> None:
    with pytest.raises(ValueError, match="duplicate tool plugin name"):
        ToolCatalog([keyed, RecordingToolPlugin(KEYED)])
    clash = RecordingToolPlugin(replace(OPEN, name="other", tools=KEYED.tools))
    with pytest.raises(ValueError, match="duplicate tool name"):
        ToolCatalog([keyed, clash])
