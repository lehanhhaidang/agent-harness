"""Integration tests for P2-01: deployment isolation, disabled deployments, role restrict, and attachments."""

from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from enums.deployments import DeploymentKind
from libs.caller import AppId, DeploymentId, RoleId, WorkspaceId
from models import App, AppRole, Conversation, Deployment, MessageAttachment, UploadedFile, Workspace
from repositories.apps.app_repository import SqlAppStore
from repositories.chat.chat_repository import SqlChatStore
from repositories.widget.widget_repository import SqlEndUserStore, SqlPublicAppDirectory
from services.apps.contracts import RoleInUseError
from services.chat.contracts import NewRun, Owner, RunNotFoundError
from services.files.contracts import FileId

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "owner-password"}


def _seed_workspace_and_app(session_factory: sessionmaker[Session]) -> tuple[WorkspaceId, AppId, RoleId]:
    with session_factory.begin() as session:
        ws = Workspace(name=f"ws-{uuid4()}")
        session.add(ws)
        session.flush()
        app = App(workspace_id=ws.id, name="Support")
        session.add(app)
        session.flush()
        role = AppRole(workspace_id=ws.id, app_id=app.id, name="guest")
        session.add(role)
        session.flush()
        return WorkspaceId(ws.id), AppId(app.id), RoleId(role.id)


def _add_widget_deployment(
    session_factory: sessionmaker[Session],
    workspace_id: WorkspaceId,
    app_id: AppId,
    code: str,
    *,
    enabled: bool = True,
    anonymous_role_id: UUID | None = None,
) -> DeploymentId:
    with session_factory.begin() as session:
        dep = Deployment(
            workspace_id=workspace_id,
            app_id=app_id,
            kind=DeploymentKind.WIDGET,
            name=f"widget-{code}",
            code=code,
            enabled=enabled,
            site_key=f"pk_{code}",
            allowed_origins=["https://host.example"],
            anonymous_enabled=anonymous_role_id is not None,
            anonymous_role_id=anonymous_role_id,
        )
        session.add(dep)
        session.flush()
        return DeploymentId(dep.id)


def test_end_users_and_conversations_are_isolated_per_deployment(session_factory: sessionmaker[Session]) -> None:
    workspace_id, app_id, role_id = _seed_workspace_and_app(session_factory)
    dep1 = _add_widget_deployment(session_factory, workspace_id, app_id, "dep-one", anonymous_role_id=role_id)
    dep2 = _add_widget_deployment(session_factory, workspace_id, app_id, "dep-two", anonymous_role_id=role_id)

    directory = SqlPublicAppDirectory(session_factory)
    end_users = SqlEndUserStore(session_factory)
    chat = SqlChatStore(session_factory)

    pub1, pub2 = directory.find_by_code("dep-one"), directory.find_by_code("dep-two")
    assert pub1 is not None
    assert pub2 is not None

    user1 = end_users.upsert(pub1, "user-42", is_anonymous=False)
    user2 = end_users.upsert(pub2, "user-42", is_anonymous=False)
    assert user1 != user2

    owner1 = Owner(workspace_id=workspace_id, app_id=app_id, deployment_id=dep1, end_user_id=user1)
    owner2 = Owner(workspace_id=workspace_id, app_id=app_id, deployment_id=dep2, end_user_id=user2)
    same_user_wrong_dep = Owner(workspace_id=workspace_id, app_id=app_id, deployment_id=dep2, end_user_id=user1)

    conv1 = chat.start_conversation(owner1, "guest", title="Hello")
    run1 = chat.create_run(owner1, conv1, NewRun(role="guest", role_ids=(role_id,), query="Hello", variables={}))

    assert chat.conversation_exists(owner1, conv1) is True
    assert chat.conversation_exists(owner2, conv1) is False
    assert chat.conversation_exists(same_user_wrong_dep, conv1) is False
    with pytest.raises(RunNotFoundError):
        chat.get_run(owner2, run1)
    with pytest.raises(RunNotFoundError):
        chat.get_run(same_user_wrong_dep, run1)


def test_message_attachments_persist_order_restrict_file_delete_and_cascade(
    session_factory: sessionmaker[Session],
) -> None:
    workspace_id, app_id, role_id = _seed_workspace_and_app(session_factory)
    dep_id = _add_widget_deployment(session_factory, workspace_id, app_id, "dep-files", anonymous_role_id=role_id)
    directory = SqlPublicAppDirectory(session_factory)
    pub = directory.find_by_code("dep-files")
    assert pub is not None
    user_id = SqlEndUserStore(session_factory).upsert(pub, "u-1", is_anonymous=False)

    with session_factory.begin() as session:
        f1 = UploadedFile(
            workspace_id=workspace_id,
            storage_key=f"files/{workspace_id}/1.pdf",
            name="first.pdf",
            extension="pdf",
            size_bytes=10,
            content_hash="a" * 64,
        )
        f2 = UploadedFile(
            workspace_id=workspace_id,
            storage_key=f"files/{workspace_id}/2.pdf",
            name="second.pdf",
            extension="pdf",
            size_bytes=20,
            content_hash="b" * 64,
        )
        session.add_all([f1, f2])
        session.flush()
        file_ids = (FileId(f1.id), FileId(f2.id))

    chat = SqlChatStore(session_factory)
    owner = Owner(workspace_id=workspace_id, app_id=app_id, deployment_id=dep_id, end_user_id=user_id)
    conv_id = chat.start_conversation(owner, "guest", title="Files")
    run_id = chat.create_run(
        owner,
        conv_id,
        NewRun(role="guest", role_ids=(role_id,), query="See attached", variables={}, attachment_file_ids=file_ids),
    )

    assert chat.get_run(owner, run_id).attachment_file_ids == file_ids
    loaded = chat.load(run_id)
    assert loaded is not None
    assert loaded.attachment_file_ids == file_ids

    with pytest.raises(IntegrityError), session_factory.begin() as session:
        session.execute(delete(UploadedFile).where(UploadedFile.id == file_ids[0]))

    with session_factory.begin() as session:
        session.execute(delete(Conversation).where(Conversation.id == conv_id))

    with session_factory() as session:
        assert session.scalars(select(MessageAttachment)).all() == []


def test_deleting_role_used_by_secondary_deployment_raises_role_in_use(
    session_factory: sessionmaker[Session],
) -> None:
    workspace_id, app_id, role_id = _seed_workspace_and_app(session_factory)
    _add_widget_deployment(session_factory, workspace_id, app_id, "primary", anonymous_role_id=None)
    _add_widget_deployment(session_factory, workspace_id, app_id, "secondary", anonymous_role_id=role_id)

    store = SqlAppStore(session_factory)
    with pytest.raises(RoleInUseError):
        store.delete_role(workspace_id, role_id)


def test_disabled_widget_deployment_behaves_as_unknown_app(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}
    app = client.post(
        "/console/api/apps",
        json={"name": "Support", "allowed_origins": ["https://host.example"]},
        headers=csrf,
    ).json()
    guest = client.post(f"/console/api/apps/{app['id']}/roles", json={"name": "guest"}, headers=csrf).json()
    client.put(
        f"/console/api/apps/{app['id']}",
        json={
            "name": "Support",
            "allowed_origins": ["https://host.example"],
            "anonymous_enabled": True,
            "anonymous_role": guest["name"],
        },
        headers=csrf,
    )

    with session_factory.begin() as session:
        dep = session.scalar(select(Deployment).where(Deployment.code == app["app_code"]))
        assert dep is not None
        dep.enabled = False

    assert client.get(f"/widget/api/apps/{app['app_code']}").status_code == 404
    anon = client.post(
        "/widget/api/session/anonymous",
        json={
            "app_code": app["app_code"],
            "site_key": app["site_key"],
            "session_id": "s-1-2c7a4b1d-4e8a-9c3f-2d6b-8a1e4f705f0e",
            "origin": "https://host.example",
        },
    )
    assert (anon.status_code, anon.json()["code"]) == (404, "unknown_app")
    signed = client.post("/widget/api/session", json={"app_code": app["app_code"], "host_token": "tok"})
    assert (signed.status_code, signed.json()["code"]) == (404, "unknown_app")
