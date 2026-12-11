"""App, role, and prompt rules, tested through in-memory fakes of their ports."""

from uuid import uuid4

import pytest

from enums.accounts import WorkspaceRole
from libs.caller import AccountId, AdminCaller, WorkspaceId
from services.apps.contracts import (
    AppNotFoundError,
    EmptyPromptError,
    InvalidAppSettingsError,
    ModelChoice,
    PromptVersionNotFoundError,
    RoleInUseError,
    RoleNameTakenError,
)
from services.apps.service import AppService, AppSettingsInput, PromptService
from services.apps.validation import normalize_origin
from tests.fakes.apps import InMemoryApps
from tests.fakes.providers import FakeCatalog, FakeModelPlugin


def admin(workspace_id: WorkspaceId | None = None) -> AdminCaller:
    return AdminCaller(
        account_id=AccountId(uuid4()), workspace_id=workspace_id or WorkspaceId(uuid4()), role=WorkspaceRole.ADMIN
    )


@pytest.fixture
def store() -> InMemoryApps:
    return InMemoryApps()


@pytest.fixture
def apps(store: InMemoryApps) -> AppService:
    tokens = iter(f"token{i}" for i in range(100))
    return AppService(apps=store, catalog=FakeCatalog(FakeModelPlugin()), new_token=lambda _: next(tokens))


@pytest.fixture
def prompts(store: InMemoryApps) -> PromptService:
    return PromptService(apps=store, prompts=store)


# ---------- apps ----------


def test_create_normalizes_settings_and_issues_public_codes(apps: AppService) -> None:
    app = apps.create(
        admin(),
        AppSettingsInput(
            name=" Support ",
            allowed_origins=["https://Shop.Example.com/", "https://shop.example.com", " "],
            model=ModelChoice(provider="fake", model=" m "),
        ),
    )

    assert app.settings.name == "Support"
    assert app.settings.allowed_origins == ("https://shop.example.com",)
    assert app.settings.model == ModelChoice(provider="fake", model="m")
    assert (app.app_code, app.site_key) == ("token0", "pk_token1")


@pytest.mark.parametrize("origin", ["ftp://x.com", "https://x.com/path", "https://x.com?q=1", "x.com"])
def test_origins_must_be_bare_http_origins(origin: str) -> None:
    with pytest.raises(InvalidAppSettingsError):
        normalize_origin(origin)


def test_model_choice_needs_an_installed_provider_and_both_parts(apps: AppService) -> None:
    with pytest.raises(InvalidAppSettingsError, match="Unknown provider"):
        apps.create(admin(), AppSettingsInput(name="A", model=ModelChoice(provider="nope", model="m")))
    with pytest.raises(InvalidAppSettingsError, match="both"):
        apps.create(admin(), AppSettingsInput(name="A", model=ModelChoice(provider="fake")))


def test_anonymous_access_needs_an_existing_role(apps: AppService) -> None:
    caller = admin()
    app = apps.create(caller, AppSettingsInput(name="A"))

    with pytest.raises(InvalidAppSettingsError, match="existing role"):
        apps.update(caller, app.id, AppSettingsInput(name="A", anonymous_enabled=True, anonymous_role="guest"))

    apps.add_role(caller, app.id, "Guest", ModelChoice())
    updated = apps.update(caller, app.id, AppSettingsInput(name="A", anonymous_enabled=True, anonymous_role="guest"))
    assert updated.settings.anonymous_role == "guest"


def test_anonymous_role_cannot_be_deleted(apps: AppService) -> None:
    caller = admin()
    app = apps.create(caller, AppSettingsInput(name="A"))
    guest = apps.add_role(caller, app.id, "guest", ModelChoice())
    apps.update(caller, app.id, AppSettingsInput(name="A", anonymous_enabled=True, anonymous_role="guest"))

    with pytest.raises(RoleInUseError):
        apps.delete_role(caller, guest.id)


def test_role_names_are_slugs_and_unique(apps: AppService) -> None:
    caller = admin()
    app = apps.create(caller, AppSettingsInput(name="A"))
    apps.add_role(caller, app.id, "Accountant", ModelChoice())

    with pytest.raises(RoleNameTakenError):
        apps.add_role(caller, app.id, "accountant", ModelChoice())
    with pytest.raises(InvalidAppSettingsError):
        apps.add_role(caller, app.id, "has space", ModelChoice())


def test_apps_of_another_workspace_are_invisible(apps: AppService) -> None:
    app = apps.create(admin(), AppSettingsInput(name="A"))

    with pytest.raises(AppNotFoundError):
        apps.get(admin(), app.id)


def test_rotating_the_site_key_changes_it(apps: AppService) -> None:
    caller = admin()
    app = apps.create(caller, AppSettingsInput(name="A"))

    assert apps.rotate_site_key(caller, app.id).site_key != app.site_key


# ---------- prompts ----------


def test_publish_rollback_and_history(apps: AppService, prompts: PromptService) -> None:
    caller = admin()
    app = apps.create(caller, AppSettingsInput(name="A"))
    role = apps.add_role(caller, app.id, "customer", ModelChoice())

    prompts.save_draft(caller, role.id, "v1 text")
    first = prompts.publish(caller, role.id)
    prompts.save_draft(caller, role.id, "v2 text")
    second = prompts.publish(caller, role.id)

    assert (first.role.published_version, second.role.published_version) == (1, 2)
    assert [v.version for v in second.history] == [2, 1]

    rolled = prompts.rollback(caller, role.id, 1)
    assert rolled.draft == "v1 text"
    assert rolled.role.published_version == 2


def test_empty_drafts_cannot_be_published_and_unknown_versions_fail(apps: AppService, prompts: PromptService) -> None:
    caller = admin()
    app = apps.create(caller, AppSettingsInput(name="A"))
    role = apps.add_role(caller, app.id, "customer", ModelChoice())

    with pytest.raises(EmptyPromptError):
        prompts.publish(caller, role.id)
    with pytest.raises(PromptVersionNotFoundError):
        prompts.rollback(caller, role.id, 3)


# ---------- starter role (spec UI-01, smart defaults) ----------


def test_create_with_a_starter_prompt_publishes_the_default_role(apps: AppService, prompts: PromptService) -> None:
    caller = admin()
    app = apps.create(caller, AppSettingsInput(name="A"), starter_prompt="You are a helpful assistant.")

    [role] = apps.list_roles(caller, app.id)
    assert (role.name, role.published_version, role.model) == ("default", 1, ModelChoice())
    state = prompts.state(caller, role.id)
    assert state.draft == "You are a helpful assistant."
    assert [v.content for v in state.history] == ["You are a helpful assistant."]
    assert app.settings.anonymous_enabled is False


@pytest.mark.parametrize("starter", [None, "", "   "])
def test_create_without_a_starter_prompt_has_no_roles(apps: AppService, starter: str | None) -> None:
    caller = admin()
    app = apps.create(caller, AppSettingsInput(name="A"), starter_prompt=starter)
    assert apps.list_roles(caller, app.id) == []


def test_a_too_long_starter_prompt_creates_nothing(apps: AppService) -> None:
    caller = admin()
    with pytest.raises(InvalidAppSettingsError):
        apps.create(caller, AppSettingsInput(name="A"), starter_prompt="x" * 1_000_000)
    assert apps.list_apps(caller) == []
