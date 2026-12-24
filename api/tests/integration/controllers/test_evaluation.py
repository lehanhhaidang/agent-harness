"""Question sets and evaluations end to end ( P7-02, P7-10): real PostgreSQL and Redis, fake agent and judge."""

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from io import BytesIO
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import Engine, text

from enums.evaluation import MetricName
from extensions.application_services import ApplicationServices
from libs.caller import WorkspaceId
from services.chat.contracts import (
    ModelRequest,
    ModelResult,
    RunnerEvent,
    TextChunk,
)
from services.chat.events import Usage
from services.evaluation.contracts import (
    EvaluationRow,
    JudgeModel,
    JudgeUsage,
    RowScore,
    ScoringResult,
    TextEmbedder,
    Verdict,
)
from services.evaluation.run_contracts import EvaluationId
from services.evaluation.worker import EvaluationWorker, Progress
from tests.integration.controllers.test_playground import _signed_in_app

URL = "/console/api/evaluation"
CSV = "question,expected_answer\nOne?,1\nTwo?,2\nThree?,\n"
JUDGE = {"provider": "openai", "model": "gpt-judge"}


@dataclass
class EchoAgent:
    """Answers with its prompt and the question, and breaks on the questions in `broken`."""

    broken: set[str] = field(default_factory=set)
    requests: list[ModelRequest] = field(default_factory=list)

    def run(self, request: ModelRequest, sink: Callable[[RunnerEvent], bool]) -> ModelResult:
        self.requests.append(request)
        if request.question in self.broken:
            raise RuntimeError("the worker met a bug")
        sink(TextChunk(text=f"{request.system_prompt} {request.question}"))
        return ModelResult(usage=Usage(input_tokens=5, output_tokens=2), completed=True)


@dataclass
class LengthJudge:
    """`Scorer` that likes the prompt "Better.", and passes a criterion when the answer contains it."""

    rows: list[EvaluationRow] = field(default_factory=list)
    judges: list[JudgeModel | None] = field(default_factory=list)

    def score(
        self,
        rows: Sequence[EvaluationRow],
        metrics: Sequence[MetricName],
        judge: JudgeModel | None,
        embedder: TextEmbedder | None,
        criteria: Sequence[str] = (),
    ) -> ScoringResult:
        assert embedder is None
        self.rows.extend(rows)
        self.judges.append(judge)
        scored = [
            RowScore(
                {m: 0.9 if row.answer.startswith("Better.") else 0.4 for m in metrics},
                verdicts=tuple(
                    Verdict(key, text in row.answer, f"Looked for {text}")
                    for key, text in [*enumerate(criteria), (None, row.criterion)]
                    if text
                ),
            )
            for row in rows
        ]
        return ScoringResult(scored, JudgeUsage(len(rows), 10, 1))


@dataclass
class Queue:
    queued: list[tuple[WorkspaceId, EvaluationId]] = field(default_factory=list)

    def enqueue(self, workspace_id: WorkspaceId, evaluation_id: EvaluationId) -> None:
        self.queued.append((workspace_id, evaluation_id))


class World:
    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.app, self.csrf = _signed_in_app(client)
        self.agent, self.judge, self.queue = EchoAgent(), LengthJudge(), Queue()
        services: ApplicationServices = client.app.state.services  # pyrefly: ignore[missing-attribute]
        scoring = replace(services.evaluation, scorer=self.judge)
        built = services.evaluation_worker
        self.worker: EvaluationWorker = replace(
            built,
            scoring=scoring,
            queue=self.queue,
            parallel=2,
            agents=replace(built.agents, chat=replace(built.agents.chat, model=self.agent)),
        )
        runs = replace(services.evaluation_runs, scoring=scoring, queue=self.queue)
        client.app.state.services = replace(  # pyrefly: ignore[missing-attribute]
            services, evaluation_runs=runs, evaluation_worker=self.worker
        )

    def upload(self, content: str = CSV, name: str = "Basics") -> Any:
        return self.client.post(
            f"{URL}/question-sets", data={"name": name}, files={"file": ("q.csv", content.encode())}, headers=self.csrf
        )

    def body(self, set_id: str, **changes: Any) -> dict[str, Any]:
        return {
            "question_set_id": set_id,
            "app_id": self.app["id"],
            "variants": [{}],
            "metrics": ["context_relevance"],
            "judge": JUDGE,
        } | changes

    def start(self, set_id: str, **changes: Any) -> Any:
        return self.client.post(f"{URL}/runs", json=self.body(set_id, **changes), headers=self.csrf)

    def edit(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        return self.client.request(method, f"{URL}/question-sets/{path}", json=body, headers=self.csrf)

    def questions(self, set_id: str) -> list[tuple[str, str | None]]:
        items = self.client.get(f"{URL}/question-sets/{set_id}").json()["items"]
        return [(item["question"], item["expected_answer"]) for item in items]

    def post(self, path: str) -> Any:
        return self.client.post(f"{URL}/runs/{path}", headers=self.csrf)

    def detail(self, run_id: str) -> dict[str, Any]:
        return self.client.get(f"{URL}/runs/{run_id}").json()

    def work(self) -> list[Progress]:
        """What the Celery task does, until nothing is queued."""
        seen = []
        while self.queue.queued:
            ids = self.queue.queued.pop(0)
            seen.append(self.worker.advance(*ids))
            if seen[-1] is Progress.MORE:
                self.queue.enqueue(*ids)
        return seen


@pytest.fixture
def world(client: TestClient) -> World:
    return World(client)


def test_two_variants_are_answered_scored_and_compared(world: World, migrated_engine: Engine) -> None:
    created = world.upload().json()
    assert (created["questions"], created["with_expected_answer"], created["ignored_columns"]) == (3, 2, [])
    other_model = {"provider": "openai", "model": "gpt-other"}

    started = world.start(
        created["id"], variants=[{}, {"prompt": "Better.", "model": other_model}], metrics=["context_recall"]
    )
    assert started.status_code == 201, started.text
    run = started.json()
    assert (run["status"], run["answers"], run["models"]) == ("pending", 6, ["gpt-test", "gpt-other"])
    assert world.work() == [Progress.MORE] * 3 + [Progress.DONE]

    detail = world.detail(run["id"])
    assert (detail["status"], detail["done"], detail["failed"], detail["judge_requests"]) == ("completed", 6, 0, 6)
    assert [v["prompt"] for v in detail["variants"]] == ["Published words.", "Better."]
    assert [v["means"][0]["mean"] for v in detail["variants"]] == pytest.approx([0.4, 0.9])
    assert detail["comparison"][0] | {"difference": None} == {
        "metric": "context_recall",
        "compared": 3,
        "difference": None,
        "better": 3,
        "worse": 0,
        "same": 0,
    }
    assert {r.model for r in world.agent.requests} == {"gpt-test", "gpt-other"}
    assert all(r.history == [] and not r.can_pause for r in world.agent.requests)

    rows = world.client.get(f"{URL}/runs/{run['id']}/rows", params={"offset": 1, "limit": 1}).json()
    assert [(r["position"], [a["answer"] for a in r["answers"]]) for r in rows] == [
        (2, ["Published words. Two?", "Better. Two?"])
    ]
    result = world.client.get(f"{URL}/runs/{run['id']}/result")
    cells = list(load_workbook(BytesIO(result.content)).worksheets[0].iter_rows(values_only=True))
    assert len(cells) == 7
    assert cells[2][:6] == (1, "B", "gpt-other", "One?", "1", "Better. One?")

    # Its channel is hidden, its tokens are not the agent's usage, and nothing is left when it is deleted.
    app = f"/console/api/apps/{world.app['id']}"
    assert world.client.get(f"{app}/deployments").json() == []
    assert all(day["messages"] == 0 for day in world.client.get(f"{app}/usage").json())
    assert world.client.delete(f"{URL}/runs/{run['id']}", headers=world.csrf).status_code == 204
    with migrated_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM messages")).scalar_one() == 0
        assert conn.execute(text("SELECT count(*) FROM evaluation_answers")).scalar_one() == 0


def test_failed_answers_can_be_asked_again(world: World) -> None:
    run = world.start(world.upload().json()["id"]).json()
    world.agent.broken = {"Two?"}
    world.work()

    first = world.detail(run["id"])
    assert (first["status"], first["done"], first["failed"]) == ("completed", 2, 1)
    assert len(world.judge.rows) == 2

    world.agent.broken = set()
    assert world.post(f"{run['id']}/resume").json()["status"] == "pending"
    world.work()
    assert (world.detail(run["id"])["done"], len(world.agent.requests)) == (3, 4)
    world.post(f"{run['id']}/resume")
    assert world.queue.queued == []


def test_a_stopped_evaluation_asks_nothing_more_and_can_go_on(world: World) -> None:
    run = world.start(world.upload().json()["id"]).json()
    world.worker.advance(*world.queue.queued[0])

    assert world.client.delete(f"{URL}/runs/{run['id']}", headers=world.csrf).json()["code"] == "evaluation_active"
    assert world.post(f"{run['id']}/resume").status_code == 409
    assert world.post(f"{run['id']}/cancel").json()["status"] == "cancelled"
    assert (world.work(), len(world.agent.requests)) == ([Progress.DONE], 2)

    world.post(f"{run['id']}/resume")
    world.work()
    assert (world.detail(run["id"])["done"], len(world.agent.requests)) == (3, 3)


def test_answers_of_a_dead_worker_are_taken_again_at_most_twice(world: World) -> None:
    run = world.start(world.upload().json()["id"]).json()
    ids = world.queue.queued[0]
    for _ in range(2):
        assert [c.question for c in world.worker.store.claim(*ids, 2)] == ["One?", "Two?"]

    world.work()

    rows = world.client.get(f"{URL}/runs/{run['id']}/rows").json()
    assert [r["answers"][0]["error_code"] for r in rows] == ["interrupted", "interrupted", None]


def test_only_one_worker_holds_an_evaluation(world: World) -> None:
    world.start(world.upload().json()["id"])
    ids = world.queue.queued[0]

    with world.worker.lock.hold(ids[1]) as held:
        assert (held, world.worker.advance(*ids)) == (True, Progress.BUSY)
    assert world.agent.requests == []


def test_a_model_that_is_gone_ends_it_before_paying_for_answers(world: World) -> None:
    run = world.start(world.upload().json()["id"]).json()
    world.client.delete("/console/api/providers/openai/credentials", headers=world.csrf)

    world.work()

    detail = world.detail(run["id"])
    assert (detail["status"], detail["error_code"]) == ("failed", "judge_not_configured")
    assert world.agent.requests == []


@pytest.mark.parametrize(
    ("changes", "status", "code"),
    [
        ({"question_set_id": str(UUID(int=1))}, 404, "question_set_not_found"),
        ({"app_id": str(UUID(int=1))}, 404, "app_not_found"),
        ({"judge": None}, 422, "judge_not_configured"),
        ({"metrics": ["semantic_similarity"]}, 422, "embedding_required"),
        ({"metrics": ["context_recall"]}, 422, "missing_expected_answers"),
        ({"metrics": []}, 422, "no_metrics"),
        ({"metrics": [], "criteria": ["Is polite."], "judge": None}, 422, "judge_not_configured"),
        ({"criteria": ["  "]}, 422, "invalid_evaluation"),
        ({"criteria": ["x" * 501]}, 422, "invalid_evaluation"),
        ({"criteria": ["Is polite.", "is  polite."]}, 422, "invalid_evaluation"),
        ({"criteria": [f"Rule {n}." for n in range(6)]}, 422, "invalid_evaluation"),
        ({"variants": [{}, {}]}, 422, "invalid_evaluation"),
        ({"variants": [{"prompt": " "}]}, 422, "invalid_evaluation"),
        ({"variants": [{"model": {"provider": "anthropic", "model": "m"}}]}, 422, "invalid_evaluation"),
    ],
)
def test_what_cannot_run_is_refused_before_it_starts(
    world: World, changes: dict[str, Any], status: int, code: str
) -> None:
    set_id = world.upload("question\nOne?\n").json()["id"]

    response = world.start(set_id, **changes)

    assert (response.status_code, response.json()["code"]) == (status, code), response.text
    assert world.queue.queued == []


def test_only_a_few_evaluations_run_at_once(world: World) -> None:
    set_id = world.upload().json()["id"]
    assert [world.start(set_id).status_code for _ in range(4)] == [201, 201, 201, 429]


def test_question_sets_are_listed_read_and_deleted(world: World) -> None:
    created = world.upload().json()
    assert world.upload().json()["code"] == "question_set_name_taken"
    assert world.upload("nothing\n1\n", name="Bad").json()["code"] == "invalid_question_file"
    run = world.start(created["id"]).json()

    detail = world.client.get(f"{URL}/question-sets/{created['id']}").json()
    assert (detail["items"][2]["question"], detail["items"][2]["expected_answer"]) == ("Three?", None)
    assert world.client.delete(f"{URL}/question-sets/{created['id']}", headers=world.csrf).status_code == 204

    assert world.client.get(f"{URL}/question-sets").json() == []
    world.work()
    assert (world.detail(run["id"])["question_set_name"], world.detail(run["id"])["done"]) == ("Basics", 3)


def test_another_workspace_sees_nothing(world: World) -> None:
    created = world.upload().json()
    run = world.start(created["id"]).json()
    services: ApplicationServices = world.client.app.state.services  # pyrefly: ignore[missing-attribute]
    other = WorkspaceId(UUID(int=9))

    assert services.question_sets.store.all(other) == []
    assert services.question_sets.store.questions(other, created["id"]) == []
    assert services.evaluation_runs.store.newest(other, 10) == []
    assert services.evaluation_runs.store.answers(other, run["id"]) == []
    assert world.worker.advance(other, EvaluationId(UUID(run["id"]))) is Progress.DONE
    assert world.detail(run["id"])["status"] == "pending"


def test_a_set_is_written_by_hand(world: World) -> None:
    created = world.edit("POST", "empty", {"name": " Real questions "})
    assert (created.status_code, created.json()["name"], created.json()["questions"]) == (201, "Real questions", 0)
    set_id = created.json()["id"]
    assert world.start(set_id).json()["code"] == "question_set_empty"

    first = world.edit("POST", f"{set_id}/questions", {"question": " One? ", "expected_answer": " 1 "}).json()
    second = world.edit("POST", f"{set_id}/questions", {"question": "Two?", "expected_answer": "  "}).json()
    assert world.questions(set_id) == [("One?", "1"), ("Two?", None)]

    changed = world.edit("PATCH", f"{set_id}/questions/{first['id']}", {"question": "Uno?"}).json()
    assert changed == {
        "id": first["id"],
        "question": "Uno?",
        "expected_answer": None,
        "criterion": None,
        "source": None,
    }
    assert world.edit("DELETE", f"{set_id}/questions/{second['id']}").status_code == 204
    assert world.questions(set_id) == [("Uno?", None)]

    assert world.edit("PATCH", set_id, {"name": "Renamed"}).json()["name"] == "Renamed"
    assert world.start(set_id).status_code == 201


def test_an_evaluation_keeps_the_questions_it_started_with(world: World) -> None:
    set_id = world.upload().json()["id"]
    ids = [item["id"] for item in world.client.get(f"{URL}/question-sets/{set_id}").json()["items"]]
    world.edit("DELETE", f"{set_id}/questions/{ids[0]}")
    world.edit("POST", f"{set_id}/questions", {"question": "Four?"})
    run = world.start(set_id).json()

    world.edit("PATCH", f"{set_id}/questions/{ids[1]}", {"question": "Changed?"})
    world.edit("PATCH", set_id, {"name": "Renamed"})

    # Counted from 1 without the gap of the removed question, so the first page is full.
    rows = world.client.get(f"{URL}/runs/{run['id']}/rows?limit=2").json()
    assert [(row["position"], row["question"]) for row in rows] == [(1, "Two?"), (2, "Three?")]
    rows = world.client.get(f"{URL}/runs/{run['id']}/rows?offset=2").json()
    assert [(row["position"], row["question"]) for row in rows] == [(3, "Four?")]
    assert world.detail(run["id"])["question_set_name"] == "Basics"


@pytest.mark.parametrize(
    ("method", "path", "body", "status", "code"),
    [
        ("POST", "empty", {"name": "Basics"}, 409, "question_set_name_taken"),
        ("POST", "empty", {"name": "  "}, 422, "invalid_evaluation"),
        ("PATCH", "{other}", {"name": "Basics"}, 409, "question_set_name_taken"),
        ("PATCH", "{gone}", {"name": "New"}, 404, "question_set_not_found"),
        ("POST", "{gone}/questions", {"question": "One?"}, 404, "question_set_not_found"),
        ("POST", "{other}/questions", {"question": "  "}, 422, "invalid_evaluation"),
        ("PATCH", "{other}/questions/{question}", {"question": "One?"}, 404, "question_not_found"),
        ("DELETE", "{other}/questions/{question}", None, 404, "question_not_found"),
    ],
)
def test_edits_that_are_refused(
    world: World, method: str, path: str, body: dict[str, Any] | None, status: int, code: str
) -> None:
    basics = world.upload().json()["id"]
    question = world.client.get(f"{URL}/question-sets/{basics}").json()["items"][0]["id"]
    other = world.edit("POST", "empty", {"name": "Other"}).json()["id"]

    response = world.edit(method, path.format(other=other, gone=uuid4(), question=question), body)

    assert (response.status_code, response.json()["code"]) == (status, code), response.text
    assert world.questions(basics) == [("One?", "1"), ("Two?", "2"), ("Three?", None)]


def test_questions_added_at_once_all_get_a_place_up_to_the_limit(world: World) -> None:
    services: ApplicationServices = world.client.app.state.services  # pyrefly: ignore[missing-attribute]
    sets = replace(services.question_sets, max_rows=lambda: 5)
    world.client.app.state.services = replace(services, question_sets=sets)  # pyrefly: ignore[missing-attribute]
    set_id = world.edit("POST", "empty", {"name": "Busy"}).json()["id"]

    def add(number: int) -> int:
        return world.edit("POST", f"{set_id}/questions", {"question": f"{number}?"}).status_code

    with ThreadPoolExecutor(8) as pool:
        codes = sorted(pool.map(add, range(8)))

    assert codes == [201] * 5 + [422] * 3
    assert len(world.questions(set_id)) == 5


def test_criteria_are_judged_compared_and_exported(world: World) -> None:
    created = world.upload("question,criteria\nOne?,One\nTwo?,\nThree?,Better\n").json()
    assert (created["with_criterion"], created["ignored_columns"]) == (2, [])

    # Criteria alone: no score and no embedding.
    run = world.start(created["id"], metrics=[], criteria=[" Better. "], variants=[{}, {"prompt": "Better."}]).json()
    question = world.client.get(f"{URL}/question-sets/{created['id']}").json()["items"][0]
    assert question["criterion"] == "One"
    world.edit("PATCH", f"{created['id']}/questions/{question['id']}", {"question": "One?", "criterion": "Changed"})
    world.work()

    detail = world.detail(run["id"])
    assert (detail["status"], detail["criteria"], detail["comparison"]) == ("completed", ["Better."], [])
    assert [v["verdicts"] for v in detail["variants"]] == [
        [{"criterion": 0, "passed": 0, "judged": 3}, {"criterion": None, "passed": 1, "judged": 2}],
        [{"criterion": 0, "passed": 3, "judged": 3}, {"criterion": None, "passed": 2, "judged": 2}],
    ]
    assert detail["criteria_comparison"] == [
        {"criterion": 0, "compared": 3, "better": 3, "worse": 0, "same": 0},
        {"criterion": None, "compared": 2, "better": 1, "worse": 0, "same": 1},
    ]
    assert detail["failed_criteria"] == 3

    first = world.client.get(f"{URL}/runs/{run['id']}/rows").json()[0]
    assert first["criterion"] == "One"
    assert first["answers"][0]["verdicts"] == [
        {"criterion": 0, "passed": False, "reason": "Looked for Better.", "problem": None},
        {"criterion": None, "passed": True, "reason": "Looked for One", "problem": None},
    ]
    result = world.client.get(f"{URL}/runs/{run['id']}/result")
    cells = list(load_workbook(BytesIO(result.content)).worksheets[0].iter_rows(values_only=True))
    assert cells[0][6:11] == ("Better.", "Better. (reason)", "criterion", "criterion_result", "criterion_reason")
    assert cells[1][6:11] == ("fail", "Looked for Better.", "One", "pass", "Looked for One")
    assert cells[3][6:11] == ("fail", "Looked for Better.", None, None, None)


def test_only_failed_questions_are_paged(world: World) -> None:
    created = world.upload("question\n" + "".join(f"{n}{' ok' if n % 2 else ''}?\n" for n in range(1, 8))).json()
    run = world.start(created["id"], criteria=["ok"]).json()
    world.work()

    def page(offset: int) -> list[int]:
        params = {"failed_criteria": True, "offset": offset, "limit": 2}
        rows = world.client.get(f"{URL}/runs/{run['id']}/rows", params=params).json()
        return [row["position"] for row in rows]

    assert world.detail(run["id"])["failed_criteria"] == 3
    assert [page(0), page(2), page(4)] == [[2, 4], [6], []]


def test_an_evaluation_from_before_criteria_can_go_on(world: World, migrated_engine: Engine) -> None:
    run = world.start(world.upload().json()["id"]).json()
    world.worker.advance(*world.queue.queued[0])
    world.post(f"{run['id']}/cancel")
    with migrated_engine.begin() as conn:  # What the migration gives rows that were there before it.
        conn.execute(text("UPDATE evaluation_runs SET criteria = DEFAULT"))
        conn.execute(text("UPDATE evaluation_answers SET verdicts = DEFAULT, criterion = DEFAULT"))

    world.post(f"{run['id']}/resume")
    world.work()

    detail = world.detail(run["id"])
    assert (detail["status"], detail["done"], detail["criteria"]) == ("completed", 3, [])
    assert detail["variants"][0]["verdicts"] == []
