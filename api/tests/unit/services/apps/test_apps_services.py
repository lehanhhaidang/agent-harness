"""App and prompt rules, tested through in-memory fakes of their ports."""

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
    return PromptService(prompts=store)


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

    prompts.save_draft(caller, app.id, "v1 text")
    first = prompts.publish(caller, app.id)
    prompts.save_draft(caller, app.id, "v2 text")
    second = prompts.publish(caller, app.id)

    assert (first.published_version, second.published_version) == (1, 2)
    assert [v.version for v in second.history] == [2, 1]

    rolled = prompts.rollback(caller, app.id, 1)
    assert rolled.draft == "v1 text"
    assert rolled.published_version == 2


def test_empty_drafts_cannot_be_published_and_unknown_versions_fail(apps: AppService, prompts: PromptService) -> None:
    caller = admin()
    app = apps.create(caller, AppSettingsInput(name="A"))

    with pytest.raises(EmptyPromptError):
        prompts.publish(caller, app.id)
    with pytest.raises(PromptVersionNotFoundError):
        prompts.rollback(caller, app.id, 3)


def test_prompts_of_another_workspace_are_invisible(apps: AppService, prompts: PromptService) -> None:
    app = apps.create(admin(), AppSettingsInput(name="A"))

    with pytest.raises(AppNotFoundError):
        prompts.save_draft(admin(), app.id, "text")


# ---------- starter prompt (spec UI-01, smart defaults) ----------


def test_create_with_a_starter_prompt_publishes_it(apps: AppService, prompts: PromptService) -> None:
    caller = admin()
    app = apps.create(caller, AppSettingsInput(name="A"), starter_prompt="You are a helpful assistant.")

    state = prompts.state(caller, app.id)
    assert state.published_version == 1
    assert state.draft == "You are a helpful assistant."
    assert [v.content for v in state.history] == ["You are a helpful assistant."]
    assert app.settings.anonymous_enabled is False


@pytest.mark.parametrize("starter", [None, "", "   "])
def test_create_without_a_starter_prompt_publishes_nothing(
    apps: AppService, prompts: PromptService, starter: str | None
) -> None:
    caller = admin()
    app = apps.create(caller, AppSettingsInput(name="A"), starter_prompt=starter)
    assert prompts.state(caller, app.id).published_version is None


def test_a_too_long_starter_prompt_creates_nothing(apps: AppService) -> None:
    caller = admin()
    with pytest.raises(InvalidAppSettingsError):
        apps.create(caller, AppSettingsInput(name="A"), starter_prompt="x" * 1_000_000)
    assert apps.list_apps(caller) == []
