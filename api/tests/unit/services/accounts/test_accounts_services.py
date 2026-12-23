"""Use-case rules of the accounts slice, tested through fakes of their ports."""

from uuid import uuid4

import pytest

from enums.accounts import WorkspaceRole
from libs.caller import AccountId, AdminCaller
from services.accounts.contracts import (
    EmailTakenError,
    ForbiddenError,
    InitPasswordRequiredError,
    InvalidCredentialsError,
    InvalidSessionError,
    LoginLockedError,
    MemberNotFoundError,
    SetupAlreadyDoneError,
    WrongPasswordError,
)
from services.accounts.members import MemberService, NewMemberInput
from services.accounts.sessions import SessionService
from services.accounts.setup import SetupInput, SetupService
from tests.fakes.accounts import (
    FIXED_NOW,
    FakeAccessTokens,
    FakeHasher,
    InMemoryAccounts,
    InMemoryLimiter,
    InMemoryRefreshTokens,
)

OWNER_EMAIL, OWNER_PASSWORD = "owner@example.com", "owner-password"


@pytest.fixture
def accounts() -> InMemoryAccounts:
    return InMemoryAccounts()


@pytest.fixture
def hasher() -> FakeHasher:
    return FakeHasher()


def make_setup(accounts: InMemoryAccounts, hasher: FakeHasher, init_password: str | None = None) -> SetupService:
    return SetupService(store=accounts, hasher=hasher, clock=lambda: FIXED_NOW, init_password=init_password)


def setup_input(init_password: str | None = None) -> SetupInput:
    return SetupInput(
        workspace_name=" Default ",
        owner_email=" Owner@Example.com ",
        owner_name="Owner",
        owner_password=OWNER_PASSWORD,
        init_password=init_password,
    )


@pytest.fixture
def sessions(accounts: InMemoryAccounts, hasher: FakeHasher) -> SessionService:
    make_setup(accounts, hasher).run(setup_input())
    return SessionService(
        accounts=accounts,
        hasher=hasher,
        access_tokens=FakeAccessTokens(),
        refresh_tokens=InMemoryRefreshTokens(),
        limiter=InMemoryLimiter(max_failures=3),
        clock=lambda: FIXED_NOW,
        access_ttl=60,
        refresh_ttl=600,
        timing_dummy_hash="hashed:dummy",
    )


# ---------- setup ----------


def test_setup_creates_owner_with_normalized_email_and_hashed_password(accounts, hasher) -> None:
    make_setup(accounts, hasher).run(setup_input())

    (stored,) = accounts.accounts.values()
    assert (stored.record.email, stored.role) == (OWNER_EMAIL, WorkspaceRole.OWNER)
    assert stored.password_hash == hasher.hash(OWNER_PASSWORD)


def test_setup_runs_only_once(accounts, hasher) -> None:
    service = make_setup(accounts, hasher)
    service.run(setup_input())

    with pytest.raises(SetupAlreadyDoneError):
        service.run(setup_input())


@pytest.mark.parametrize("given", [None, "wrong"])
def test_setup_requires_the_configured_init_password(accounts, hasher, given) -> None:
    with pytest.raises(InitPasswordRequiredError):
        make_setup(accounts, hasher, init_password="secret").run(setup_input(given))

    assert not accounts.is_setup_done()


def test_setup_status_reports_the_gate(accounts, hasher) -> None:
    status = make_setup(accounts, hasher, init_password="secret").status()

    assert (status.done, status.init_password_required) == (False, True)


# ---------- sessions ----------


def test_sign_in_issues_tokens_that_admit_the_owner(sessions: SessionService) -> None:
    tokens = sessions.sign_in("  OWNER@example.com", OWNER_PASSWORD)

    caller = sessions.admit(tokens.access_token)
    assert caller.role is WorkspaceRole.OWNER
    assert caller.account_id == tokens.account_id


def test_wrong_password_is_rejected_and_counted(sessions: SessionService) -> None:
    with pytest.raises(InvalidCredentialsError):
        sessions.sign_in(OWNER_EMAIL, "nope")

    assert sessions.limiter.is_locked(OWNER_EMAIL) is False


def test_unknown_email_still_spends_a_password_check(sessions: SessionService, hasher: FakeHasher) -> None:
    before = hasher.verify_calls

    with pytest.raises(InvalidCredentialsError):
        sessions.sign_in("nobody@example.com", "whatever")

    assert hasher.verify_calls == before + 1


def test_lockout_blocks_even_the_right_password(sessions: SessionService) -> None:
    for _ in range(3):
        with pytest.raises(InvalidCredentialsError):
            sessions.sign_in(OWNER_EMAIL, "nope")

    with pytest.raises(LoginLockedError):
        sessions.sign_in(OWNER_EMAIL, OWNER_PASSWORD)


def test_refresh_rotates_and_old_token_cannot_be_reused(sessions: SessionService) -> None:
    first = sessions.sign_in(OWNER_EMAIL, OWNER_PASSWORD)

    second = sessions.refresh(first.refresh_token)

    assert second.refresh_token != first.refresh_token
    with pytest.raises(InvalidSessionError):
        sessions.refresh(first.refresh_token)


def test_disabled_account_cannot_be_admitted_or_refreshed(sessions: SessionService, accounts) -> None:
    tokens = sessions.sign_in(OWNER_EMAIL, OWNER_PASSWORD)
    accounts.disable(tokens.account_id)

    with pytest.raises(InvalidSessionError):
        sessions.admit(tokens.access_token)
    with pytest.raises(InvalidSessionError):
        sessions.refresh(tokens.refresh_token)


def test_sign_out_revokes_the_refresh_token(sessions: SessionService) -> None:
    tokens = sessions.sign_in(OWNER_EMAIL, OWNER_PASSWORD)

    sessions.sign_out(tokens.refresh_token)

    with pytest.raises(InvalidSessionError):
        sessions.refresh(tokens.refresh_token)


# ---------- members ----------


def owner_caller(accounts: InMemoryAccounts) -> AdminCaller:
    owner = next(a for a in accounts.accounts.values() if a.role is WorkspaceRole.OWNER)
    return AdminCaller(account_id=owner.record.id, workspace_id=owner.workspace_id, role=WorkspaceRole.OWNER)


def test_owner_adds_and_removes_an_admin(sessions, accounts, hasher) -> None:
    members, owner = MemberService(accounts=accounts, hasher=hasher), owner_caller(accounts)

    added = members.add(owner, NewMemberInput(email="Admin@Example.com", name="Admin", password="admin-pass"))
    assert (added.account.email, added.role) == ("admin@example.com", WorkspaceRole.ADMIN)

    members.remove(owner, added.account.id)
    assert [m.role for m in members.list(owner)] == [WorkspaceRole.OWNER]


def test_admin_cannot_add_admins_or_remove_the_owner(sessions, accounts, hasher) -> None:
    owner = owner_caller(accounts)
    admin = AdminCaller(account_id=AccountId(uuid4()), workspace_id=owner.workspace_id, role=WorkspaceRole.ADMIN)
    members = MemberService(accounts=accounts, hasher=hasher)

    with pytest.raises(ForbiddenError):
        members.add(admin, NewMemberInput(email="x@example.com", name="X", password="password1"))
    with pytest.raises(ForbiddenError):
        members.remove(admin, owner.account_id)


def test_owner_cannot_remove_themselves_or_reuse_an_email(sessions, accounts, hasher) -> None:
    members, owner = MemberService(accounts=accounts, hasher=hasher), owner_caller(accounts)

    with pytest.raises(ForbiddenError):
        members.remove(owner, owner.account_id)
    with pytest.raises(EmailTakenError):
        members.add(owner, NewMemberInput(email=OWNER_EMAIL, name="Dup", password="password1"))
    with pytest.raises(MemberNotFoundError):
        members.remove(owner, AccountId(uuid4()))


def test_owner_and_admins_manage_members_but_admins_not_admins(sessions, accounts, hasher) -> None:
    members, owner = MemberService(accounts=accounts, hasher=hasher), owner_caller(accounts)
    other_admin = members.add(owner, NewMemberInput(email="a2@example.com", name="A2", password="password1"))
    admin = AdminCaller(account_id=AccountId(uuid4()), workspace_id=owner.workspace_id, role=WorkspaceRole.ADMIN)
    staff = NewMemberInput(email="staff@example.com", name="Staff", password="password1", role=WorkspaceRole.MEMBER)

    added = members.add(admin, staff)
    assert added.role is WorkspaceRole.MEMBER
    with pytest.raises(ForbiddenError):
        members.remove(admin, other_admin.account.id)
    members.remove(admin, added.account.id)

    by_owner = members.add(owner, staff)
    members.remove(owner, by_owner.account.id)


def test_members_manage_nobody(sessions, accounts, hasher) -> None:
    members, owner = MemberService(accounts=accounts, hasher=hasher), owner_caller(accounts)
    staff = members.add(
        owner, NewMemberInput(email="staff@example.com", name="Staff", password="password1", role=WorkspaceRole.MEMBER)
    )
    member = AdminCaller(account_id=staff.account.id, workspace_id=owner.workspace_id, role=WorkspaceRole.MEMBER)

    with pytest.raises(ForbiddenError):
        members.add(
            member, NewMemberInput(email="x@example.com", name="X", password="password1", role=WorkspaceRole.MEMBER)
        )
    with pytest.raises(ForbiddenError):
        members.add(
            owner, NewMemberInput(email="y@example.com", name="Y", password="password1", role=WorkspaceRole.OWNER)
        )


def test_guessing_the_current_password_locks_the_account(sessions: SessionService) -> None:
    caller = sessions.admit(sessions.sign_in(OWNER_EMAIL, OWNER_PASSWORD).access_token)
    for _ in range(3):
        with pytest.raises(WrongPasswordError):
            sessions.change_password(caller, "guess", "a-new-password")

    with pytest.raises(LoginLockedError):
        sessions.change_password(caller, OWNER_PASSWORD, "a-new-password")
