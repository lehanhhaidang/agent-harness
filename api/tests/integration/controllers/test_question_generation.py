"""Question sets generated from documents, end to end (spec P7-05a): real PostgreSQL and Redis, a scripted writer."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, update
from sqlalchemy.orm import Session

from enums.evaluation import QuestionKind
from enums.knowledge import DocumentStatus
from enums.providers import ProviderErrorKind
from extensions.application_services import ApplicationServices
from libs.caller import WorkspaceId
from models import AppKnowledgeBase, Document, KnowledgeBase, Segment, UploadedFile
from services.evaluation.contracts import JudgeModel, JudgeUsage, ScoringCallError
from services.evaluation.generation_contracts import Passage, Reply
from services.evaluation.run_contracts import Question, QuestionSetId
from services.evaluation.worker import Progress
from services.retrieval.contracts import AppRetrievalResult
from tests.integration.controllers.test_playground import _signed_in_app

URL = "/console/api/evaluation"
MODEL = {"provider": "openai", "model": "gpt-writer"}
ONE_CALL = JudgeUsage(1, 10, 2)


@dataclass
class Writer:
    """Asks about the first word of a passage. `refused` fail the check, `broken` fail the provider."""

    refused: set[str] = field(default_factory=set)
    broken: set[str] = field(default_factory=set)
    same: bool = False
    calls: int = 0
    seen: list[tuple[str, QuestionKind, str]] = field(default_factory=list)
    checked: list[tuple[QuestionKind, list[str]]] = field(default_factory=list)
    during: Callable[[], object] = lambda: None

    def write(
        self, model: JudgeModel, kind: QuestionKind, passage: Passage, agent_prompt: str
    ) -> Reply[Question | None]:
        assert (model.model, agent_prompt) == ("gpt-writer", "Published words.")
        word = passage.content.split()[0]
        self.calls += 1
        self.seen.append((word, kind, passage.document_name))
        self.during()
        if word in self.broken:
            raise ScoringCallError("judge", ProviderErrorKind.QUOTA, retryable=False)
        return Reply(Question("Same?" if self.same else f"{word} {kind}?", f"About {word}."), ONE_CALL)

    def check(self, model: JudgeModel, kind: QuestionKind, question: Question, passages: Sequence[str]) -> Reply[bool]:
        self.calls += 1
        self.checked.append((kind, list(passages)))
        return Reply(question.question.split()[0] not in self.refused, ONE_CALL)


class NoResults:
    def __init__(self) -> None:
        self.queries: list[str] = []

    def retrieve_for_app(self, workspace_id: WorkspaceId, app_id: UUID, requester: object, query: str) -> Any:
        self.queries.append(query)
        return AppRetrievalResult(searched=True)


@dataclass
class Queue:
    queued: list[tuple[WorkspaceId, QuestionSetId]] = field(default_factory=list)

    def enqueue(self, workspace_id: WorkspaceId, set_id: QuestionSetId) -> None:
        self.queued.append((workspace_id, set_id))


class World:
    def __init__(self, client: TestClient, engine: Engine) -> None:
        self.client, self.engine = client, engine
        self.app, self.csrf = _signed_in_app(client)
        self.workspace_id = UUID(client.get("/console/api/me").json()["workspace_id"])
        self.writer, self.search, self.queue = Writer(), NoResults(), Queue()
        services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
        built = services.question_generation_worker
        self.worker = replace(built, writer=self.writer, search=self.search, queue=self.queue, parallel=2)  # pyrefly: ignore[bad-argument-type]
        client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
            services,
            question_generation=replace(services.question_generation, queue=self.queue),
            question_generation_worker=self.worker,
        )
        self.base = self.knowledge_base("Handbook")

    def knowledge_base(self, name: str, *, linked: bool = True, filters: Sequence[dict[str, Any]] = ()) -> str:
        with Session(self.engine) as session, session.begin():
            fields = [{"name": "status", "type": "text"}]
            row = KnowledgeBase(workspace_id=self.workspace_id, name=name, property_fields=fields)
            session.add(row)
            session.flush()
            if linked:
                session.add(
                    AppKnowledgeBase(
                        workspace_id=self.workspace_id,
                        app_id=UUID(self.app["id"]),
                        knowledge_base_id=row.id,
                        filters=[*filters],
                    )
                )
            return str(row.id)

    def document(self, name: str, words: Sequence[str], base: str | None = None, **changes: Any) -> str:
        """A document with one long passage per word."""
        with Session(self.engine) as session, session.begin():
            stored = UploadedFile(
                workspace_id=self.workspace_id,
                storage_key=str(uuid4()),
                name=name,
                extension="txt",
                size_bytes=1,
                content_hash="0",
            )
            session.add(stored)
            session.flush()
            values: dict[str, Any] = {
                "workspace_id": self.workspace_id,
                "knowledge_base_id": UUID(base or self.base),
                "file_id": stored.id,
                "name": name,
                "position": 1,
                "status": DocumentStatus.READY,
            }
            row = Document(**(values | changes))
            session.add(row)
            session.flush()
            for position, word in enumerate(words, start=1):
                session.add(self.passage(row, word, position))
            return str(row.id)

    def passage(self, document: Document, word: str, position: int, **changes: Any) -> Segment:
        content = f"{word} " + "filler " * 40
        values: dict[str, Any] = {
            "workspace_id": self.workspace_id,
            "knowledge_base_id": document.knowledge_base_id,
            "document_id": document.id,
            "position": position,
            "content": content,
            "content_hash": "0",
            "char_count": len(content),
        }
        return Segment(**(values | changes))

    def generate(self, **changes: Any) -> Any:
        body = {
            "name": "Generated",
            "app_id": self.app["id"],
            "knowledge_base_ids": [self.base],
            "questions": 4,
            "kinds": ["direct"],
            "model": MODEL,
        }
        return self.client.post(f"{URL}/question-sets/generate", json=body | changes, headers=self.csrf)

    def post(self, path: str, **body: Any) -> Any:
        return self.client.post(f"{URL}/{path}", json=body, headers=self.csrf)

    def set(self, set_id: str) -> dict[str, Any]:
        return self.client.get(f"{URL}/question-sets/{set_id}").json()

    def work(self) -> list[Progress]:
        seen = []
        while self.queue.queued:
            ids = self.queue.queued.pop(0)
            seen.append(self.worker.advance(*ids))
            if seen[-1] is Progress.MORE:
                self.queue.enqueue(*ids)
        return seen


@pytest.fixture
def world(client: TestClient, migrated_engine: Engine) -> World:
    return World(client, migrated_engine)


def _run_body(world: World, set_id: str) -> dict[str, Any]:
    return {
        "question_set_id": set_id,
        "app_id": world.app["id"],
        "variants": [{}],
        "metrics": ["context_relevance"],
        "judge": MODEL,
    }


def test_questions_are_generated_reviewed_and_then_used(world: World) -> None:
    world.document("a.txt", ["Alpha", "Beta", "Gamma", "Delta"])
    started = world.generate(kinds=["direct", "out_of_scope"])
    assert started.status_code == 202, started.text
    set_id = started.json()["id"]
    assert (started.json()["status"], started.json()["generation"]["wanted"]) == ("generating", 4)

    assert world.work() == [Progress.MORE] * 2 + [Progress.DONE]

    found = world.set(set_id)
    assert (found["status"], found["questions"], found["with_expected_answer"]) == ("review", 4, 4)
    assert found["generation"] == {
        "wanted": 4,
        "made": 4,
        "skipped": 0,
        "requests": 8,
        "input_tokens": 80,
        "output_tokens": 16,
        "error_code": None,
    }
    assert [item["source"]["kind"] for item in found["items"]] == ["direct", "out_of_scope"] * 2
    first = found["items"][0]
    assert first["source"]["document_name"] == "a.txt"
    assert first["source"]["passage"].startswith(first["question"].split()[0])
    # Only out-of-scope questions are searched for, and what the search found is their evidence.
    assert len(world.search.queries) == 2
    assert all((passages == []) is (kind == "out_of_scope") for kind, passages in world.writer.checked)

    refused = world.post("runs", **_run_body(world, set_id))
    assert (refused.status_code, refused.json()["code"]) == (409, "question_set_not_ready")
    world.client.delete(f"{URL}/question-sets/{set_id}/questions/{first['id']}", headers=world.csrf)
    assert world.post(f"question-sets/{set_id}/accept").json()["status"] == "ready"
    assert world.post("runs", **_run_body(world, set_id)).status_code == 201


def test_what_fails_the_check_is_replaced_until_the_tries_are_used_up(world: World) -> None:
    world.document("a.txt", [f"Word{n}" for n in range(12)])
    world.writer.refused = {f"Word{n}" for n in range(12)}
    set_id = world.generate().json()["id"]

    world.work()

    found = world.set(set_id)
    assert (found["status"], found["generation"]["made"], found["generation"]["skipped"]) == ("failed", 0, 6)
    assert world.writer.calls == 12  # 3 calls per question wanted, at most.
    # A question written by hand makes the set usable after all.
    assert world.post(f"question-sets/{set_id}/questions", question="Mine?").status_code == 201
    assert world.post(f"question-sets/{set_id}/accept").json()["status"] == "ready"


def test_a_question_that_is_there_already_is_left_out(world: World) -> None:
    world.document("a.txt", ["One", "Two", "Three", "Four"])
    world.writer.same = True
    set_id = world.generate(questions=2).json()["id"]

    world.work()

    found = world.set(set_id)
    assert (found["status"], found["questions"], found["generation"]["skipped"]) == ("review", 1, 2)


def test_long_documents_do_not_take_every_place(world: World) -> None:
    world.document("long.txt", [f"Long{n}" for n in range(30)])
    for name in ("a.txt", "b.txt", "c.txt"):
        world.document(name, [name])

    world.generate()
    world.work()

    assert {document for _, _, document in world.writer.seen} == {"long.txt", "a.txt", "b.txt", "c.txt"}


def test_only_passages_the_agent_can_find_are_used(world: World, migrated_engine: Engine) -> None:
    active = {"field": "status", "operator": "is", "value": "active", "or_empty": False}
    filtered = world.knowledge_base("Filtered", filters=[active])
    world.document("yes.txt", ["Yes"], filtered, properties={"status": "active"})
    world.document("old.txt", ["Old"], filtered, properties={"status": "old"})
    world.document("off.txt", ["Off"], enabled=False)
    world.document("busy.txt", ["Busy"], status=DocumentStatus.QUEUED)
    world.document("other.txt", ["Other"], world.knowledge_base("Not linked", linked=False))
    mixed = UUID(world.document("mixed.txt", ["Good"]))
    with Session(migrated_engine) as session, session.begin():
        document = session.get_one(Document, mixed)
        parent = world.passage(document, "Parent", 2)
        session.add(parent)
        session.flush()
        session.add(world.passage(document, "Child", 3, parent_id=parent.id))
        session.add(world.passage(document, "Hidden", 4, enabled=False))
        session.add(world.passage(document, "Short", 5, char_count=199))

    world.generate(knowledge_base_ids=[world.base, filtered], questions=10)
    world.work()

    assert {word for word, _, _ in world.writer.seen} == {"Yes", "Good", "Parent"}


def test_only_the_chosen_documents_are_used(world: World) -> None:
    chosen = world.document("a.txt", ["Alpha"])
    world.document("b.txt", ["Beta"])

    world.generate(document_ids=[chosen])
    world.work()

    assert {word for word, _, _ in world.writer.seen} == {"Alpha"}


def test_a_stopped_generation_keeps_what_it_has(world: World) -> None:
    world.document("a.txt", ["One", "Two", "Three", "Four"])
    set_id = world.generate().json()["id"]
    world.worker.advance(*world.queue.queued[0])

    for method, path, body in (
        ("DELETE", set_id, None),
        ("POST", f"{set_id}/questions", {"question": "Mine?"}),
    ):
        response = world.client.request(method, f"{URL}/question-sets/{path}", json=body, headers=world.csrf)
        assert (response.status_code, response.json()["code"]) == (409, "question_set_generating")
    # Accepting is only for a set that waits for review.
    assert world.post(f"question-sets/{set_id}/accept").json()["status"] == "generating"

    assert world.post(f"question-sets/{set_id}/stop").json()["status"] == "review"
    assert (world.work(), world.set(set_id)["questions"], world.writer.calls) == ([Progress.DONE], 2, 4)
    assert world.client.delete(f"{URL}/question-sets/{set_id}", headers=world.csrf).status_code == 204


def test_questions_made_while_it_was_stopped_are_dropped_but_paid(world: World) -> None:
    world.document("a.txt", ["One", "Two"])
    set_id = world.generate(questions=2).json()["id"]
    world.writer.during = lambda: world.worker.store.finish(*world.queue.queued[0])

    world.worker.advance(*world.queue.queued[0])

    found = world.set(set_id)
    assert (found["status"], found["questions"], found["generation"]["requests"]) == ("failed", 0, 4)


def test_a_provider_error_ends_it_and_keeps_the_questions(world: World) -> None:
    world.document("a.txt", ["One", "Two", "Three", "Four"])
    set_id = world.generate().json()["id"]
    world.worker.advance(*world.queue.queued[0])
    world.writer.broken = {"One", "Two", "Three", "Four"}

    assert world.work() == [Progress.DONE]

    found = world.set(set_id)
    assert (found["status"], found["questions"], found["generation"]["error_code"]) == ("review", 2, "quota")


def test_a_model_or_an_agent_that_is_gone_ends_it_before_a_call(world: World) -> None:
    world.document("a.txt", ["One"])
    set_id = world.generate().json()["id"]
    world.client.delete("/console/api/providers/openai/credentials", headers=world.csrf)

    world.work()

    found = world.set(set_id)
    assert (found["status"], found["generation"]["error_code"]) == ("failed", "judge_not_configured")
    assert world.writer.calls == 0


def test_only_one_worker_holds_a_set_and_passages_may_disappear(world: World, migrated_engine: Engine) -> None:
    world.document("a.txt", ["One", "Two"])
    set_id = world.generate().json()["id"]
    ids = world.queue.queued[0]
    with world.worker.lock.hold(ids[1]) as held:
        assert (held, world.worker.advance(*ids)) == (True, Progress.BUSY)
    with Session(migrated_engine) as session, session.begin():
        session.execute(update(Segment).values(enabled=False))

    world.work()

    assert (world.set(set_id)["status"], world.writer.calls) == ("failed", 0)


@pytest.mark.parametrize(
    ("changes", "status", "code"),
    [
        ({"app_id": str(UUID(int=1))}, 404, "app_not_found"),
        ({"knowledge_base_ids": [str(UUID(int=1))]}, 422, "invalid_evaluation"),
        ({"document_ids": [str(UUID(int=1))]}, 422, "invalid_evaluation"),
        ({"questions": 100_000}, 422, "invalid_evaluation"),
        ({"model": {"provider": "anthropic", "model": "m"}}, 422, "judge_not_configured"),
        ({}, 422, "knowledge_empty"),
    ],
)
def test_what_cannot_run_is_refused_before_a_call(
    world: World, changes: dict[str, Any], status: int, code: str
) -> None:
    response = world.generate(**changes)

    assert (response.status_code, response.json()["code"]) == (status, code), response.text
    assert world.queue.queued == []
    assert world.client.get(f"{URL}/question-sets").json() == []


def test_a_generation_counts_as_a_running_evaluation(world: World) -> None:
    world.document("a.txt", ["One"])
    codes = [world.generate(name=f"Set {n}").status_code for n in range(4)]
    assert codes == [202, 202, 202, 429]
    ready = world.client.post(
        f"{URL}/question-sets",
        data={"name": "Ready"},
        files={"file": ("q.csv", b"question\nOne?\n")},
        headers=world.csrf,
    ).json()
    assert world.post("runs", **_run_body(world, ready["id"])).json()["code"] == "too_many_evaluations"


def test_another_workspace_changes_nothing(world: World) -> None:
    world.document("a.txt", ["One"])
    set_id = QuestionSetId(UUID(world.generate().json()["id"]))
    other, store = WorkspaceId(UUID(int=9)), world.worker.store

    assert store.job(other, set_id) is None
    store.finish(other, set_id)
    assert world.worker.advance(other, set_id) is Progress.DONE
    assert world.set(str(set_id))["status"] == "generating"
