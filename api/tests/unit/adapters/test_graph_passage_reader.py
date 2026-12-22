from collections.abc import Callable, Mapping
from uuid import uuid4

import pytest

from adapters.knowledge_graph.passage_reader import ATTEMPTS, MESSAGES, ChatPassageReader
from enums.providers import ProviderErrorKind
from libs.caller import WorkspaceId
from services.chat.contracts import ChatModelError, ModelRequest, ModelResult, RunnerEvent, TextChunk
from services.chat.events import Usage
from services.knowledge.contracts import EmbeddingChoice, KnowledgeBaseId
from services.knowledge_graph.contracts import GraphEngineError, GraphSettings, GraphSpace

SPACE = GraphSpace(
    WorkspaceId(uuid4()),
    KnowledgeBaseId(uuid4()),
    EmbeddingChoice("openai", "small"),
    8,
    GraphSettings(True, "openai", "reader"),
)


class Runner:
    def __init__(self, *failures: ProviderErrorKind) -> None:
        self.failures = list(failures)
        self.requests: list[ModelRequest] = []

    def run(self, request: ModelRequest, sink: Callable[[RunnerEvent], bool]) -> ModelResult:
        self.requests.append(request)
        if self.failures:
            raise ChatModelError(self.failures.pop(0))
        sink(TextChunk("entity"))
        sink(TextChunk("|Acme"))
        return ModelResult(Usage(input_tokens=7, output_tokens=3), completed=True)


class Keys:
    def __init__(self, keys: Mapping[str, str] | None) -> None:
        self.keys = keys

    def decrypted_credentials(self, workspace_id: WorkspaceId, provider: str) -> Mapping[str, str] | None:
        return self.keys


def reader(runner: Runner, waits: list[float], keys: Mapping[str, str] | None = None) -> ChatPassageReader:
    return ChatPassageReader(runner, Keys(keys if keys is not None else {"api_key": "k"}), waits.append)


def test_the_answer_is_joined_and_counted() -> None:
    runner = Runner()

    reply = reader(runner, []).ask(SPACE, "rules", "passage")

    assert (reply.text, reply.input_tokens, reply.output_tokens) == ("entity|Acme", 7, 3)
    sent = runner.requests[0]
    assert (sent.system_prompt, sent.question, sent.model, list(sent.history)) == ("rules", "passage", "reader", [])


def test_a_rate_limit_is_waited_out_with_growing_pauses() -> None:
    waits: list[float] = []

    assert reader(Runner(ProviderErrorKind.RATE_LIMIT, ProviderErrorKind.UNAVAILABLE), waits).ask(SPACE, "", "p").text
    assert len(waits) == 2
    assert waits[0] < waits[1]


@pytest.mark.parametrize(("kind", "calls"), [(ProviderErrorKind.AUTH, 1), (ProviderErrorKind.RATE_LIMIT, ATTEMPTS)])
def test_a_lasting_failure_says_why(kind: ProviderErrorKind, calls: int) -> None:
    runner = Runner(*[kind] * 10)

    with pytest.raises(GraphEngineError, match=MESSAGES[kind]):
        reader(runner, []).ask(SPACE, "", "p")

    assert len(runner.requests) == calls


def test_a_provider_without_credentials_is_not_called() -> None:
    runner = Runner()
    asking = ChatPassageReader(runner, Keys(None), lambda _: None)

    with pytest.raises(GraphEngineError):
        asking.ask(SPACE, "", "p")
    assert runner.requests == []
