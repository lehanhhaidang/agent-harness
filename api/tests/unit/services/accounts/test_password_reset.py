from uuid import uuid4

import pytest

from enums.accounts import WorkspaceRole
from libs.caller import AccountId, AdminCaller, WorkspaceId
from services.accounts.contracts import ForbiddenError, MemberNotFoundError, NewAccount
from services.accounts.password_reset import PasswordResetService
from tests.fakes.accounts import FakeHasher, InMemoryAccounts, InMemoryLimiter

HASHER = FakeHasher()


class World:
    def __init__(self) -> None:
        self.accounts = InMemoryAccounts()
        self.limiter = InMemoryLimiter(max_failures=1)
        self.service = PasswordResetService(self.accounts, HASHER, self.limiter)
        self.workspace = self.accounts.create_workspace("Mine", self._account("owner"))
        self.ids = {"owner": self.accounts.list_members(self.workspace)[0].account.id}
        for name, role in (
            ("admin", WorkspaceRole.ADMIN),
            ("admin2", WorkspaceRole.ADMIN),
            ("staff", WorkspaceRole.MEMBER),
        ):
            self.ids[name] = self.accounts.add_member(self.workspace, self._account(name), role).account.id

    def caller(self, name: str, workspace: WorkspaceId | None = None) -> AdminCaller:
        role = self.accounts.accounts[self.ids[name]].role
        return AdminCaller(account_id=self.ids[name], workspace_id=workspace or self.workspace, role=role)

    def password_of(self, name: str) -> str:
        return self.accounts.accounts[self.ids[name]].password_hash

    @staticmethod
    def _account(name: str) -> NewAccount:
        return NewAccount(email=f"{name}@example.com", name=name, password_hash=HASHER.hash("old"))


@pytest.fixture
def world() -> World:
    return World()


@pytest.mark.parametrize(("caller", "target"), [("owner", "admin"), ("owner", "staff"), ("admin", "staff")])
def test_a_reset_changes_the_password_ends_sessions_and_lifts_the_lockout(world: World, caller, target) -> None:
    world.limiter.record_failure(f"{target}@example.com")

    world.service.for_member(world.caller(caller), world.ids[target], "new")

    assert world.password_of(target) == HASHER.hash("new")
    assert world.accounts.accounts[world.ids[target]].session_version == 1
    assert not world.limiter.is_locked(f"{target}@example.com")


@pytest.mark.parametrize(
    ("caller", "target"),
    [("admin", "owner"), ("admin", "admin2"), ("admin", "admin"), ("owner", "owner"), ("staff", "admin")],
)
def test_nobody_resets_someone_they_may_not_manage(world: World, caller, target) -> None:
    with pytest.raises(ForbiddenError):
        world.service.for_member(world.caller(caller), world.ids[target], "new")
    assert world.password_of(target) == HASHER.hash("old")


def test_an_account_of_another_workspace_is_not_found(world: World) -> None:
    with pytest.raises(MemberNotFoundError):
        world.service.for_member(world.caller("owner", WorkspaceId(uuid4())), world.ids["staff"], "new")
    with pytest.raises(MemberNotFoundError):
        world.service.for_member(world.caller("owner"), AccountId(uuid4()), "new")


def test_the_operator_resets_the_owner_by_email(world: World) -> None:
    world.service.by_operator(" Owner@Example.com ", "new")
    assert world.password_of("owner") == HASHER.hash("new")
    with pytest.raises(MemberNotFoundError):
        world.service.by_operator("nobody@example.com", "new")
