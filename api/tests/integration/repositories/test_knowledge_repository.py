"""SQL knowledge store against a real PostgreSQL: workspace scoping and the read-access rules."""

import hashlib
from uuid import uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from enums.knowledge import DocumentStatus
from libs.caller import AccountId, WorkspaceId
from models import Account, App, AppRole, Document, Segment, Workspace
from repositories.knowledge.knowledge_repository import SqlKnowledgeStore
from services.apps.contracts import RoleId
from services.files.contracts import FileKey, StoredFile
from services.knowledge.contracts import (
    DocumentNotFoundError,
    EmbeddingChoice,
    KnowledgeBaseNameTakenError,
    KnowledgeBaseNotFoundError,
    KnowledgeBaseRolesInUseError,
    KnowledgeBaseSettings,
    NewDocument,
    RolesOutsideKnowledgeBaseError,
    UnknownRolesError,
)


def workspace(session_factory: sessionmaker[Session], name: str) -> WorkspaceId:
    with session_factory.begin() as session:
        ws = Workspace(name=name)
        session.add(ws)
        session.flush()
        return WorkspaceId(ws.id)


def account(session_factory: sessionmaker[Session]) -> AccountId:
    with session_factory.begin() as session:
        admin = Account(email=f"{uuid4()}@example.com", name="Admin", password_hash="hash")
        session.add(admin)
        session.flush()
        return AccountId(admin.id)


def roles(session_factory: sessionmaker[Session], workspace_id: WorkspaceId, *names: str) -> list[RoleId]:
    with session_factory.begin() as session:
        app = App(workspace_id=workspace_id, name=f"app-{uuid4()}")
        session.add(app)
        session.flush()
        created = [AppRole(workspace_id=workspace_id, app_id=app.id, name=n) for n in names]
        session.add_all(created)
        session.flush()
        return [RoleId(r.id) for r in created]


def new_document(workspace_id: WorkspaceId, name: str = "a.pdf", created_by: AccountId | None = None) -> NewDocument:
    data = name.encode()
    stored = StoredFile(
        key=FileKey(f"files/{workspace_id}/{uuid4()}.pdf"),
        workspace_id=workspace_id,
        filename=name,
        extension="pdf",
        size_bytes=len(data),
        content_hash=hashlib.sha256(data).hexdigest(),
    )
    return NewDocument(file=stored, name=name, created_by=created_by or CREATOR[0])


CREATOR: list[AccountId] = []


@pytest.fixture
def store(session_factory: sessionmaker[Session]) -> SqlKnowledgeStore:
    """The store, plus one real account recorded as the uploader of every test document."""
    CREATOR[:] = [account(session_factory)]
    return SqlKnowledgeStore(session_factory)


def test_knowledge_bases_are_scoped_to_their_workspace(
    store: SqlKnowledgeStore, session_factory: sessionmaker[Session]
) -> None:
    ws_a, ws_b = workspace(session_factory, "A"), workspace(session_factory, "B")
    kb = store.create_knowledge_base(ws_a, KnowledgeBaseSettings(name="HR"))

    assert store.create_knowledge_base(ws_b, KnowledgeBaseSettings(name="HR")).settings.name == "HR"
    assert [k.id for k in store.list_knowledge_bases(ws_a)] == [kb.id]
    with pytest.raises(KnowledgeBaseNotFoundError):
        store.get_knowledge_base(ws_b, kb.id)
    with pytest.raises(KnowledgeBaseNotFoundError):
        store.add_document(ws_b, kb.id, new_document(ws_b))
    with pytest.raises(KnowledgeBaseNameTakenError):
        store.create_knowledge_base(ws_a, KnowledgeBaseSettings(name="HR"))


def test_documents_are_scoped_to_workspace_and_knowledge_base(
    store: SqlKnowledgeStore, session_factory: sessionmaker[Session]
) -> None:
    ws = workspace(session_factory, "A")
    kb, other = (store.create_knowledge_base(ws, KnowledgeBaseSettings(name=n)) for n in ("HR", "Sales"))
    first = store.add_document(ws, kb.id, new_document(ws, "a.pdf"))
    second = store.add_document(ws, kb.id, new_document(ws, "b.pdf"))

    assert [d.name for d in store.list_documents(ws, kb.id)] == ["a.pdf", "b.pdf"]
    assert (first.status, second.status) == (DocumentStatus.QUEUED, DocumentStatus.QUEUED)
    with pytest.raises(DocumentNotFoundError):
        store.get_document(ws, other.id, first.id)
    with pytest.raises(DocumentNotFoundError):
        store.get_document(workspace(session_factory, "B"), kb.id, first.id)


def test_roles_must_exist_in_the_same_workspace(
    store: SqlKnowledgeStore, session_factory: sessionmaker[Session]
) -> None:
    ws_a, ws_b = workspace(session_factory, "A"), workspace(session_factory, "B")
    [mine] = roles(session_factory, ws_a, "staff")
    [foreign] = roles(session_factory, ws_b, "staff")
    kb = store.create_knowledge_base(ws_a, KnowledgeBaseSettings(name="HR"))

    assert store.set_knowledge_base_roles(ws_a, kb.id, [mine]).role_ids == (mine,)
    with pytest.raises(UnknownRolesError):
        store.set_knowledge_base_roles(ws_a, kb.id, [mine, foreign])
    with pytest.raises(UnknownRolesError):
        store.set_knowledge_base_roles(ws_a, kb.id, [RoleId(uuid4())])


def test_granting_roles_keeps_the_roles_already_granted(
    store: SqlKnowledgeStore, session_factory: sessionmaker[Session]
) -> None:
    ws_a, ws_b = workspace(session_factory, "A"), workspace(session_factory, "B")
    other_app, support = roles(session_factory, ws_a, "other-app", "support")
    [foreign] = roles(session_factory, ws_b, "staff")
    kb = store.create_knowledge_base(ws_a, KnowledgeBaseSettings(name="HR"))
    store.set_knowledge_base_roles(ws_a, kb.id, [other_app])

    granted = store.grant_knowledge_base_roles(ws_a, kb.id, [support, other_app])

    assert set(granted.role_ids) == {other_app, support}
    with pytest.raises(UnknownRolesError):
        store.grant_knowledge_base_roles(ws_a, kb.id, [foreign])
    assert set(store.get_knowledge_base(ws_a, kb.id).role_ids) == {other_app, support}


def test_document_roles_must_be_a_subset_of_the_knowledge_base_roles(
    store: SqlKnowledgeStore, session_factory: sessionmaker[Session]
) -> None:
    ws = workspace(session_factory, "A")
    staff, manager, guest = roles(session_factory, ws, "staff", "manager", "guest")
    kb = store.create_knowledge_base(ws, KnowledgeBaseSettings(name="HR"))
    store.set_knowledge_base_roles(ws, kb.id, [staff, manager])
    doc = store.add_document(ws, kb.id, new_document(ws))

    assert doc.role_ids == ()
    assert store.set_document_roles(ws, kb.id, doc.id, [manager]).role_ids == (manager,)
    with pytest.raises(RolesOutsideKnowledgeBaseError):
        store.set_document_roles(ws, kb.id, doc.id, [guest])
    assert store.set_document_roles(ws, kb.id, doc.id, []).role_ids == ()


def test_narrowing_the_knowledge_base_is_refused_while_documents_use_the_role(
    store: SqlKnowledgeStore, session_factory: sessionmaker[Session]
) -> None:
    ws = workspace(session_factory, "A")
    staff, manager = roles(session_factory, ws, "staff", "manager")
    kb = store.create_knowledge_base(ws, KnowledgeBaseSettings(name="HR"))
    store.set_knowledge_base_roles(ws, kb.id, [staff, manager])
    doc = store.add_document(ws, kb.id, new_document(ws, "salaries.pdf"))
    store.set_document_roles(ws, kb.id, doc.id, [manager])

    with pytest.raises(KnowledgeBaseRolesInUseError) as refused:
        store.set_knowledge_base_roles(ws, kb.id, [staff])
    assert refused.value.document_names == ("salaries.pdf",)
    assert set(store.get_knowledge_base(ws, kb.id).role_ids) == {staff, manager}

    store.set_document_roles(ws, kb.id, doc.id, [])
    assert store.set_knowledge_base_roles(ws, kb.id, [staff]).role_ids == (staff,)


def test_deleting_a_role_removes_its_grants_everywhere(
    store: SqlKnowledgeStore, session_factory: sessionmaker[Session]
) -> None:
    ws = workspace(session_factory, "A")
    staff, manager = roles(session_factory, ws, "staff", "manager")
    kb = store.create_knowledge_base(ws, KnowledgeBaseSettings(name="HR"))
    store.set_knowledge_base_roles(ws, kb.id, [staff, manager])
    doc = store.add_document(ws, kb.id, new_document(ws))
    store.set_document_roles(ws, kb.id, doc.id, [manager])

    with session_factory.begin() as session:
        session.delete(session.get(AppRole, manager))

    assert store.get_knowledge_base(ws, kb.id).role_ids == (staff,)
    assert store.get_document(ws, kb.id, doc.id).role_ids == ()


def test_changing_the_embedding_requeues_documents(
    store: SqlKnowledgeStore, session_factory: sessionmaker[Session]
) -> None:
    ws = workspace(session_factory, "A")
    settings = KnowledgeBaseSettings(name="HR", embedding=EmbeddingChoice("openai", "text-embedding-3-small"))
    kb = store.create_knowledge_base(ws, settings)
    doc = store.add_document(ws, kb.id, new_document(ws))
    with session_factory.begin() as session:
        session.execute(update(Document).where(Document.id == doc.id).values(status=DocumentStatus.READY))

    unchanged = store.update_knowledge_base(
        ws, kb.id, KnowledgeBaseSettings(name="HR v2", embedding=settings.embedding)
    )
    assert unchanged.settings.name == "HR v2"
    assert store.get_document(ws, kb.id, doc.id).status is DocumentStatus.READY

    store.update_knowledge_base(
        ws, kb.id, KnowledgeBaseSettings(name="HR v2", embedding=EmbeddingChoice("openai", "text-embedding-3-large"))
    )
    assert store.get_document(ws, kb.id, doc.id).status is DocumentStatus.QUEUED


def test_deleting_returns_storage_keys_and_removes_rows(
    store: SqlKnowledgeStore, session_factory: sessionmaker[Session]
) -> None:
    ws = workspace(session_factory, "A")
    kb = store.create_knowledge_base(ws, KnowledgeBaseSettings(name="HR"))
    one, two = new_document(ws, "a.pdf"), new_document(ws, "b.pdf")
    doc = store.add_document(ws, kb.id, one)
    store.add_document(ws, kb.id, two)
    with session_factory.begin() as session:
        session.add(
            Segment(
                workspace_id=ws,
                knowledge_base_id=kb.id,
                document_id=doc.id,
                position=1,
                content="x",
                content_hash="h",
                char_count=1,
            )
        )

    assert store.delete_document(ws, kb.id, doc.id).keys == (one.file.key,)
    assert store.delete_knowledge_base(ws, kb.id).keys == (two.file.key,)
    with session_factory() as session:
        assert session.scalars(select(Segment)).all() == []
        assert session.scalars(select(Document)).all() == []
