"""Integration tests for P2-01: deployment isolation, disabled deployments, and attachments."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from enums.deployments import DeploymentKind
from libs.caller import AppId, DeploymentId, WorkspaceId
from models import App, Conversation, Deployment, MessageAttachment, UploadedFile, Workspace
from repositories.chat.chat_repository import SqlChatStore
from repositories.widget.widget_repository import SqlEndUserStore, SqlPublicAppDirectory
from services.chat.contracts import NewRun, Owner, RunNotFoundError
from services.files.contracts import FileId
from tests.integration.controllers.test_widget_chat import add_widget

OWNER = {"workspace_name": "Default", "email": "owner@example.com", "name": "Owner", "password": "Owner-password1"}


def _seed_workspace_and_app(session_factory: sessionmaker[Session]) -> tuple[WorkspaceId, AppId]:
    with session_factory.begin() as session:
        ws = Workspace(name=f"ws-{uuid4()}")
        session.add(ws)
        session.flush()
        app = App(workspace_id=ws.id, name="Support")
        session.add(app)
        session.flush()
        return WorkspaceId(ws.id), AppId(app.id)


def _add_widget_deployment(
    session_factory: sessionmaker[Session],
    workspace_id: WorkspaceId,
    app_id: AppId,
    code: str,
    *,
    enabled: bool = True,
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
            anonymous_enabled=True,
        )
        session.add(dep)
        session.flush()
        return DeploymentId(dep.id)


def test_end_users_and_conversations_are_isolated_per_deployment(session_factory: sessionmaker[Session]) -> None:
    workspace_id, app_id = _seed_workspace_and_app(session_factory)
    dep1 = _add_widget_deployment(session_factory, workspace_id, app_id, "dep-one")
    dep2 = _add_widget_deployment(session_factory, workspace_id, app_id, "dep-two")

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

    conv1 = chat.start_conversation(owner1, title="Hello")
    run1 = chat.create_run(owner1, conv1, NewRun(query="Hello", variables={}))

    assert chat.conversation_exists(owner1, conv1) is True
    assert chat.conversation_exists(owner2, conv1) is False
    assert chat.conversation_exists(same_user_wrong_dep, conv1) is False
    with pytest.raises(RunNotFoundError):
        chat.get_run(owner2, run1)
    with pytest.raises(RunNotFoundError):
        chat.get_run(same_user_wrong_dep, run1)


def test_the_latest_conversation_is_found_per_place(session_factory: sessionmaker[Session]) -> None:
    workspace_id, app_id = _seed_workspace_and_app(session_factory)
    deployment = _add_widget_deployment(session_factory, workspace_id, app_id, "dep-places")
    public = SqlPublicAppDirectory(session_factory).find_by_code("dep-places")
    assert public is not None
    user = SqlEndUserStore(session_factory).upsert(public, "u-1", is_anonymous=False)
    owner = Owner(workspace_id=workspace_id, app_id=app_id, deployment_id=deployment, end_user_id=user)
    chat = SqlChatStore(session_factory)

    unscoped = chat.start_conversation(owner)
    private = chat.start_conversation(owner, scope="private:900")
    channel = chat.start_conversation(owner, scope="channel:100")

    assert chat.latest_conversation(owner) == unscoped
    assert chat.latest_conversation(owner, "private:900") == private
    assert chat.latest_conversation(owner, "channel:100") == channel
    assert chat.latest_conversation(owner, "channel:200") is None


def test_message_attachments_persist_order_restrict_file_delete_and_cascade(
    session_factory: sessionmaker[Session],
) -> None:
    workspace_id, app_id = _seed_workspace_and_app(session_factory)
    dep_id = _add_widget_deployment(session_factory, workspace_id, app_id, "dep-files")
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
    conv_id = chat.start_conversation(owner, title="Files")
    run_id = chat.create_run(
        owner,
        conv_id,
        NewRun(query="See attached", variables={}, attachment_file_ids=file_ids),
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


def test_disabled_widget_deployment_behaves_as_unknown_app(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    client.post("/console/api/setup", json=OWNER)
    client.post("/console/api/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}
    app = client.post("/console/api/apps", json={"name": "Support"}, headers=csrf).json()
    widget = add_widget(client, csrf, app["id"], allowed_origins=["https://host.example"], anonymous_enabled=True)
    app = app | {"app_code": widget["code"], "site_key": widget["site_key"]}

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
