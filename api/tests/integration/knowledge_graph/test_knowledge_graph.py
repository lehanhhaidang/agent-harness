"""Knowledge graphs on a real PostgreSQL, with a scripted model and embedder (spec P1-later-06)."""

import re
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from adapters.knowledge_graph.lightrag_engine import SCHEMA, DatabaseAddress, LightRagEngine, Reply
from domain.knowledge.properties import PropertyCondition, PropertyField
from enums.accounts import WorkspaceRole
from enums.knowledge import PropertyOperator, PropertyType
from libs.caller import AdminCaller, WorkspaceId
from repositories.knowledge_graph.graph_repository import SqlGraphStore
from services.knowledge.contracts import DocumentId, EmbeddingChoice, GeneralChunking, KnowledgeBaseId, PropertyChange
from services.knowledge_graph.contracts import (
    GraphEngineError,
    GraphSettings,
    GraphSpace,
    InvalidGraphSettingsError,
    SyncOutcome,
)
from services.knowledge_graph.service import KnowledgeGraphService
from services.retrieval.contracts import GraphContext, SearchScope
from tests.integration.knowledge_world import World, build_world

ON = GraphSettings(enabled=True, provider="fake", model="reader")
CONTRACT = b"Acme pays Beta under Clause 1.\n\nClause 1 is limited by Clause 7.\n\nClause 7 points to Annex B."


@dataclass
class ScriptedReader:
    """Reads names off a passage and relates neighbours, in LightRAG's output format."""

    calls: list[str] = field(default_factory=list)
    fail_on: str | None = None

    def ask(self, space: GraphSpace, system_prompt: str, prompt: str) -> Reply:
        passage = prompt.rsplit("---Input Text---", 1)[-1]
        self.calls.append(passage)
        if self.fail_on and self.fail_on in passage:
            raise GraphEngineError("The model provider's quota is used up.")
        names = list(dict.fromkeys(re.findall(r"Acme|Beta|Clause \d+|Annex \w", passage)))
        rows = [f"entity<|#|>{n}<|#|>Term<|#|>{n} of the contract" for n in names]
        rows += [
            f"relation<|#|>{a}<|#|>{b}<|#|>refers<|#|>{a} refers to {b}" for a, b in zip(names, names[1:], strict=False)
        ]
        return Reply("\n".join([*rows, "<|COMPLETE|>"]), 10, 5)


@dataclass
class Queue:
    asked: int = 0

    def enqueue(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> None:
        self.asked += 1


@dataclass
class Lock:
    free: bool = True

    @contextmanager
    def hold(self) -> Generator[bool]:
        yield self.free


class Providers:
    def configured_providers(self, workspace_id: WorkspaceId) -> set[str]:
        return {"fake"}

    def require_model(self, workspace_id: WorkspaceId, provider: str | None, model: str | None) -> None:
        pass


@dataclass
class Graphs:
    world: World
    reader: ScriptedReader
    lock: Lock
    queue: Queue
    service: KnowledgeGraphService

    @property
    def admin(self) -> AdminCaller:
        return AdminCaller(self.world.account_id, self.world.workspace_id, WorkspaceRole.OWNER)

    def base(self, *files: bytes) -> tuple[KnowledgeBaseId, list[DocumentId]]:
        kb = self.world.knowledge_base(GeneralChunking(max_chars=100, overlap_chars=0))
        return kb, [self.add(kb, data) for data in files]

    def add(self, kb: KnowledgeBaseId, data: bytes) -> DocumentId:
        doc = self.world.upload(kb, f"{uuid4().hex[:6]}.txt", data)
        self.world.index(kb, doc)
        return doc

    def sync(self, kb: KnowledgeBaseId) -> int:
        for done in range(20):
            if self.service.sync_next(self.world.workspace_id, kb) is SyncOutcome.DONE:
                return done
        raise AssertionError("the graph never settled")

    def ask(self, kb: KnowledgeBaseId, question: str, *conditions: PropertyCondition) -> GraphContext:
        record = self.world.knowledge.get_knowledge_base(self.world.workspace_id, kb)
        return self.service.search(SearchScope(self.world.workspace_id, kb, conditions), record, question, 8)

    def engine_rows(self, kb: KnowledgeBaseId) -> int:
        with self.world.sessions() as session:
            tables = session.scalars(
                text(
                    "SELECT table_name FROM information_schema.columns"
                    f" WHERE table_schema = '{SCHEMA}' AND column_name = 'workspace'"
                )
            ).all()
            return sum(
                session.scalar(
                    text(f'SELECT count(*) FROM {SCHEMA}."{t}" WHERE starts_with(workspace, :kb)'), {"kb": kb.hex}
                )
                or 0
                for t in tables
            )


_ENGINES: dict[str, LightRagEngine] = {}


@pytest.fixture
def graphs(session_factory: sessionmaker[Session], database_url: str, tmp_path: Path) -> Graphs:
    world = build_world(session_factory, tmp_path)
    url = urlparse(database_url)
    reader = ScriptedReader()
    # LightRAG keeps one connection pool per process, so the tests share one engine as a worker does.
    engine = _ENGINES.get(database_url)
    if engine is None:
        engine = _ENGINES[database_url] = LightRagEngine(
            DatabaseAddress(
                url.hostname or "", url.port or 5432, url.username or "", url.password or "", url.path.lstrip("/")
            ),
            session_factory,
            reader,
            world.embedder,
        )
    engine._reader = reader
    engine._embedder = world.embedder
    engine._sessions = session_factory
    lock, queue = Lock(), Queue()
    service = KnowledgeGraphService(world.knowledge, SqlGraphStore(session_factory), engine, lock, queue, Providers())
    return Graphs(world, reader, lock, queue, service)


def test_a_graph_is_off_until_turned_on(graphs: Graphs) -> None:
    kb, _ = graphs.base(CONTRACT)

    assert graphs.sync(kb) == 0
    assert graphs.reader.calls == []
    assert graphs.ask(kb, "What limits Clause 1?") == GraphContext()
    overview = graphs.service.overview(graphs.admin, kb)
    assert (overview.waiting, overview.passages_to_build) == (1, overview.passages)


def test_building_finds_relations_with_the_passages_that_state_them(graphs: Graphs) -> None:
    kb, (doc,) = graphs.base(CONTRACT)
    graphs.service.save(graphs.admin, kb, ON)
    assert graphs.queue.asked == 1

    assert graphs.sync(kb) == 1

    overview = graphs.service.overview(graphs.admin, kb)
    assert (overview.ready, overview.waiting, overview.passages_to_build, overview.error) == (1, 0, 0, None)
    assert len(graphs.reader.calls) == overview.passages == len(graphs.world.segments(doc))
    found = graphs.ask(kb, "Clause 1 refers to Clause 7")
    limited = next(r for r in found.relations if {r.source, r.target} == {"Clause 1", "Clause 7"})
    passages = {c.segment_id: c for c in found.chunks}
    assert "Clause 7" in passages[limited.segment_ids[0]].content
    assert all(c.from_graph and c.document_id == doc for c in found.chunks)
    assert all(set(r.segment_ids) <= set(passages) for r in found.relations)
    assert graphs.sync(kb) == 0


def test_the_same_text_twice_is_two_documents(graphs: Graphs) -> None:
    kb, docs = graphs.base(CONTRACT, CONTRACT, b"Acme owns Beta.", b"Acme owns Beta.")
    graphs.service.save(graphs.admin, kb, ON)

    graphs.sync(kb)

    assert graphs.service.overview(graphs.admin, kb).ready == len(docs)


def test_a_deleted_document_leaves_the_graph(graphs: Graphs) -> None:
    kb, (first, second) = graphs.base(CONTRACT, b"Annex B is owned by Beta.")
    graphs.service.save(graphs.admin, kb, ON)
    graphs.sync(kb)

    graphs.world.knowledge.delete_document(graphs.world.workspace_id, kb, first)
    assert all(c.document_id == second for c in graphs.ask(kb, "Annex B refers to Beta").chunks)
    assert graphs.sync(kb) == 1

    found = graphs.ask(kb, "Annex B refers to Beta")
    assert [{r.source, r.target} for r in found.relations] == [{"Annex B", "Beta"}]


def test_a_document_read_again_is_built_again(graphs: Graphs) -> None:
    kb, (doc,) = graphs.base(CONTRACT)
    graphs.service.save(graphs.admin, kb, ON)
    graphs.sync(kb)
    calls = len(graphs.reader.calls)

    graphs.world.knowledge.requeue_document(graphs.world.workspace_id, kb, doc)
    graphs.world.index(kb, doc)
    assert graphs.service.overview(graphs.admin, kb).waiting == 1
    assert graphs.sync(kb) == 1

    assert len(graphs.reader.calls) == calls, "unchanged passages are not paid for again"
    assert graphs.ask(kb, "Clause 1 refers to Clause 7").relations


def test_disabled_documents_and_segments_are_not_used(graphs: Graphs) -> None:
    kb, (doc,) = graphs.base(CONTRACT)
    graphs.service.save(graphs.admin, kb, ON)
    graphs.sync(kb)

    graphs.world.knowledge.set_document_enabled(graphs.world.workspace_id, kb, doc, False)

    assert graphs.ask(kb, "Clause 1 refers to Clause 7") == GraphContext()


def test_conditions_on_properties_hold_for_the_graph(graphs: Graphs) -> None:
    kb, (active, expired) = graphs.base(
        b"Clause 1 is limited by Clause 7.", b"Clause 1 no longer needs Clause 7 or Annex B."
    )
    world = graphs.world
    fields = (PropertyField("status", PropertyType.TEXT),)
    world.knowledge.set_property_fields(world.workspace_id, kb, fields)
    for doc, status in ((active, "active"), (expired, "expired")):
        change = PropertyChange(world.workspace_id, kb, (doc,), fields, {"status": status})
        world.knowledge.change_document_properties(change)
    graphs.service.save(graphs.admin, kb, ON)
    graphs.sync(kb)
    question = "Clause 1 refers to Clause 7"
    assert {c.document_id for c in graphs.ask(kb, question).chunks} == {active, expired}

    found = graphs.ask(kb, question, PropertyCondition("status", PropertyOperator.IS, "active"))

    assert {c.document_id for c in found.chunks} == {active}
    assert found.relations == (), "its description also tells what the expired document says"
    only = graphs.ask(kb, question, PropertyCondition("status", PropertyOperator.IS, "expired"))
    assert [{r.source, r.target} for r in only.relations] == [{"Clause 7", "Annex B"}]


def test_the_model_reads_which_section_a_passage_is_from(graphs: Graphs) -> None:
    kb, _ = graphs.base(b"# Payment\n\nAcme pays Beta.")
    graphs.service.save(graphs.admin, kb, ON)
    graphs.sync(kb)

    assert "Payment\n# Payment" in graphs.reader.calls[0]
    assert graphs.ask(kb, "Acme refers to Beta").chunks[0].heading == "Payment"


def test_a_failure_is_reported_and_only_a_rebuild_tries_again(graphs: Graphs) -> None:
    kb, _ = graphs.base(CONTRACT, b"Annex C is owned by Beta.")
    graphs.reader.fail_on = "Annex C"
    graphs.service.save(graphs.admin, kb, ON)

    assert graphs.sync(kb) == 2
    overview = graphs.service.overview(graphs.admin, kb)
    assert (overview.ready, overview.failed) == (1, 1)
    assert overview.error == "The model provider's quota is used up."

    graphs.reader.fail_on = None
    graphs.service.rebuild(graphs.admin, kb)
    assert graphs.sync(kb) == 1
    assert graphs.service.overview(graphs.admin, kb).ready == 2


def test_other_guidance_waits_for_a_rebuild(graphs: Graphs) -> None:
    kb, _ = graphs.base(CONTRACT)
    graphs.service.save(graphs.admin, kb, ON)
    graphs.sync(kb)

    changed = GraphSettings(enabled=True, provider="fake", model="reader", guidance="- Party: who signs")
    overview = graphs.service.save(graphs.admin, kb, changed)

    assert (overview.ready, overview.outdated, overview.passages_to_build) == (1, 1, overview.passages)
    assert graphs.sync(kb) == 0
    graphs.service.rebuild(graphs.admin, kb)
    assert graphs.sync(kb) == 1
    assert graphs.service.overview(graphs.admin, kb).outdated == 0


def test_deleting_the_knowledge_base_clears_the_engine(graphs: Graphs) -> None:
    kb, _ = graphs.base(CONTRACT)
    other, _ = graphs.base(CONTRACT)
    for base in (kb, other):
        graphs.service.save(graphs.admin, base, ON)
        graphs.sync(base)
    kept = graphs.engine_rows(other)
    assert graphs.engine_rows(kb) > 0

    graphs.world.knowledge.delete_knowledge_base(graphs.world.workspace_id, kb)
    assert graphs.sync(kb) == 0

    assert graphs.engine_rows(kb) == 0
    assert graphs.engine_rows(other) == kept


def test_another_embedding_model_starts_a_new_graph(graphs: Graphs) -> None:
    kb, (doc,) = graphs.base(CONTRACT)
    graphs.service.save(graphs.admin, kb, ON)
    graphs.sync(kb)
    before = graphs.engine_rows(kb)
    record = graphs.world.knowledge.get_knowledge_base(graphs.world.workspace_id, kb)
    settings = record.settings
    settings = type(settings)(name=settings.name, chunking=settings.chunking, embedding=EmbeddingChoice("fake", "big"))
    graphs.world.knowledge.update_knowledge_base(graphs.world.workspace_id, kb, settings)
    graphs.world.embedder.dimension = 12
    graphs.world.index(kb, doc)

    graphs.sync(kb)

    assert graphs.engine_rows(kb) == before
    assert graphs.ask(kb, "Clause 1 refers to Clause 7").relations


def test_searches_may_run_at_the_same_time(graphs: Graphs) -> None:
    kb, _ = graphs.base(CONTRACT)
    graphs.service.save(graphs.admin, kb, ON)
    graphs.sync(kb)

    with ThreadPoolExecutor(6) as pool:
        found = list(pool.map(lambda _: graphs.ask(kb, "Clause 1 refers to Clause 7"), range(12)))

    assert all(f.relations for f in found)


def test_a_busy_lock_and_bad_settings(graphs: Graphs) -> None:
    kb, _ = graphs.base(CONTRACT)
    graphs.service.save(graphs.admin, kb, ON)
    graphs.lock.free = False
    assert graphs.service.sync_next(graphs.world.workspace_id, kb) is SyncOutcome.BUSY

    for bad in (GraphSettings(enabled=True), GraphSettings(enabled=True, provider="nope", model="m")):
        with pytest.raises(InvalidGraphSettingsError):
            graphs.service.save(graphs.admin, kb, bad)
