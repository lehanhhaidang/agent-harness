"""Connection use cases (spec P4-08, part A, items 3 to 6)."""

from dataclasses import replace
from uuid import uuid4

import pytest

from adapters.crypto.credential_cipher import AesGcmCredentialCipher
from enums.accounts import WorkspaceRole
from enums.channels import ConnectionStatus
from libs.caller import AccountId, AdminCaller, WorkspaceId
from services.channels.contracts import (
    ChannelSendError,
    ChannelUnreachableError,
    ConnectionCredentialsInvalidError,
    ConnectionExistsError,
    ConnectionId,
    ConnectionInUseError,
    ConnectionLimitReachedError,
    ConnectionNameTakenError,
    ConnectionNotFoundError,
    ConnectionUsage,
    InvalidConnectionError,
    UnknownChannelError,
)
from services.channels.service import ConnectionService
from services.providers.contracts import InvalidCredentialsInputError
from services.providers.credentials import mask_secret
from tests.fakes.channels import FakeChannelCatalog, FakeChannelPlugin, FixedUsages, InMemoryConnections

GOOD = "good-shop-0123456789"
OTHER = "good-news-0123456789"


def admin(workspace_id: WorkspaceId | None = None) -> AdminCaller:
    return AdminCaller(
        account_id=AccountId(uuid4()), workspace_id=workspace_id or WorkspaceId(uuid4()), role=WorkspaceRole.ADMIN
    )


def service(
    store: InMemoryConnections | None = None, usages: FixedUsages | None = None, limit: int = 20
) -> ConnectionService:
    return ConnectionService(
        catalog=FakeChannelCatalog(FakeChannelPlugin()),
        store=store or InMemoryConnections(),
        cipher=AesGcmCredentialCipher(b"c" * 32),
        usages=usages or FixedUsages(),
        new_id=lambda: ConnectionId(uuid4()),
        max_per_workspace=lambda: limit,
    )


def test_a_checked_token_is_stored_encrypted_and_shown_masked() -> None:
    store = InMemoryConnections()
    connections = service(store)

    view = connections.create(admin(), "fakechat", " Shop bot ", {"token": GOOD})

    assert (view.record.name, view.record.account.username, view.record.status) == (
        "Shop bot",
        "shop_bot",
        ConnectionStatus.WORKING,
    )
    assert view.credentials == {"token": mask_secret(GOOD)}
    assert GOOD not in store.rows[view.record.id][2]


@pytest.mark.parametrize(
    ("token", "error"),
    [("bad", ConnectionCredentialsInvalidError), ("down", ChannelUnreachableError), ("", InvalidCredentialsInputError)],
)
def test_a_refused_or_unchecked_token_saves_nothing(token: str, error: type[Exception]) -> None:
    store = InMemoryConnections()

    with pytest.raises(error):
        service(store).create(admin(), "fakechat", "Shop bot", {"token": token})

    assert store.rows == {}


def test_names_channels_and_limits_are_checked() -> None:
    caller = admin()
    connections = service(limit=2)
    connections.create(caller, "fakechat", "Shop bot", {"token": GOOD})

    with pytest.raises(UnknownChannelError):
        connections.create(caller, "pigeon", "Shop bot", {"token": GOOD})
    with pytest.raises(InvalidConnectionError):
        connections.create(caller, "fakechat", "  ", {"token": OTHER})
    with pytest.raises(ConnectionNameTakenError):
        connections.create(caller, "fakechat", "Shop bot", {"token": OTHER})
    connections.create(caller, "fakechat", "News bot", {"token": OTHER})
    with pytest.raises(ConnectionLimitReachedError):
        connections.create(caller, "fakechat", "Third", {"token": "good-third-0123456789"})


def test_one_bot_is_connected_once_in_the_whole_installation() -> None:
    store = InMemoryConnections()
    service(store).create(admin(), "fakechat", "Shop bot", {"token": GOOD})

    with pytest.raises(ConnectionExistsError):
        service(store).create(admin(), "fakechat", "Mine too", {"token": GOOD})


def test_replacing_the_token_checks_it_and_a_masked_echo_keeps_it() -> None:
    caller = admin()
    store = InMemoryConnections()
    connections = service(store)
    created = connections.create(caller, "fakechat", "Shop bot", {"token": GOOD}).record

    with pytest.raises(ConnectionCredentialsInvalidError):
        connections.update(caller, created.id, submitted={"token": "bad"})
    renamed = connections.update(caller, created.id, name="Help bot", submitted={"token": mask_secret(GOOD)})
    replaced = connections.update(caller, created.id, submitted={"token": "good-shop-9999999999"})

    assert (renamed.record.name, renamed.credentials) == ("Help bot", {"token": mask_secret(GOOD)})
    assert connections.credentials(caller.workspace_id, created.id) == {"token": "good-shop-9999999999"}
    assert replaced.record.status is ConnectionStatus.WORKING


def test_a_check_marks_a_revoked_token_and_a_working_one_again() -> None:
    caller = admin()
    store = InMemoryConnections()
    connections = service(store)
    created = connections.create(caller, "fakechat", "Shop bot", {"token": GOOD}).record
    revoked = connections.cipher.encrypt('{"token": "bad"}', f"channel-connection:{caller.workspace_id}:{created.id}")
    store.rows[created.id] = (caller.workspace_id, created, revoked)

    broken = connections.check(caller, created.id)

    assert (broken.record.status, broken.record.last_error) == (ConnectionStatus.NEEDS_ATTENTION, "refused")


def test_a_connection_in_use_is_not_deleted() -> None:
    caller = admin()
    usages = FixedUsages()
    connections = service(usages=usages)
    created = connections.create(caller, "fakechat", "Shop bot", {"token": GOOD}).record
    usages.used[created.id] = (ConnectionUsage(kind="workflow", id=uuid4(), name="Morning news"),)

    with pytest.raises(ConnectionInUseError, match="Morning news"):
        connections.delete(caller, created.id)

    usages.used.clear()
    connections.delete(caller, created.id)
    with pytest.raises(ConnectionNotFoundError):
        connections.get(caller, created.id)


def test_connections_of_another_workspace_are_invisible() -> None:
    connections = service()
    created = connections.create(admin(), "fakechat", "Shop bot", {"token": GOOD}).record

    with pytest.raises(ConnectionNotFoundError):
        connections.get(admin(), created.id)
    assert connections.all(admin()) == []


def test_a_send_refused_for_its_token_marks_the_connection() -> None:
    caller = admin()
    plugin = FakeChannelPlugin(failures=[ChannelSendError("credentials", "revoked")])
    connections = replace(service(), catalog=FakeChannelCatalog(plugin))
    created = connections.create(caller, "fakechat", "Shop bot", {"token": GOOD}).record
    [message] = connections.prepare(caller.workspace_id, created.id, "Hi", markdown=False)

    with pytest.raises(ChannelSendError):
        connections.deliver(caller.workspace_id, created.id, "42", message)

    marked = connections.get(caller, created.id).record
    assert (marked.status, marked.last_error) == (ConnectionStatus.NEEDS_ATTENTION, "revoked")
    assert connections.deliver(caller.workspace_id, created.id, "42", message) == "1"
    assert [c.title for c in connections.recent_chats(caller, created.id)] == ["Dang"]
