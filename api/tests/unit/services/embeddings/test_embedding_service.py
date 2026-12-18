"""Embedding service: caching, batching, normalization, usage, and availability. No network."""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from uuid import UUID

import pytest

from enums.accounts import WorkspaceRole
from enums.providers import EmbeddingAvailability, EmbeddingPurpose, ProviderErrorKind
from libs.caller import AccountId, AdminCaller, WorkspaceId
from libs.vectors import pack_vector, unpack_vector
from services.embeddings.contracts import (
    EmbeddingCancelledError,
    EmbeddingError,
    EmbeddingPlugin,
    EmbeddingPluginManifest,
    EmbeddingUnavailableError,
    EmbedDocumentsRequest,
    RawEmbeddings,
    UsageEntry,
    Vector,
)
from services.embeddings.service import EmbeddingService, batches, normalized, retry_delay_seconds, text_hash

WS = WorkspaceId(UUID(int=1))
OTHER_WS = WorkspaceId(UUID(int=2))
KB = UUID(int=9)
CALLER = AdminCaller(account_id=AccountId(UUID(int=3)), workspace_id=WS, role=WorkspaceRole.ADMIN)


@dataclass
class FakePlugin:
    """Embeds text as [len(text), 1.0]; records every request."""

    max_inputs: int = 2
    max_chars: int = 1000
    tokens_per_call: int = 7
    calls: list[tuple[list[str], EmbeddingPurpose]] = field(default_factory=list)
    vectors: list[list[float]] | None = None
    failures: list[EmbeddingError | None] = field(default_factory=list)

    @property
    def manifest(self) -> EmbeddingPluginManifest:
        return EmbeddingPluginManifest("fake", "Fake", self.max_inputs, self.max_chars)

    def embed(
        self, credentials: Mapping[str, str], model: str, texts: Sequence[str], purpose: EmbeddingPurpose
    ) -> RawEmbeddings:
        assert credentials == {"api_key": "k"}
        self.calls.append((list(texts), purpose))
        if self.failures:
            error = self.failures.pop(0)
            if error is not None:
                raise error
        vectors = self.vectors if self.vectors is not None else [[float(len(t)), 1.0] for t in texts]
        return RawEmbeddings(vectors=vectors, input_tokens=self.tokens_per_call)


@dataclass
class Fakes:
    plugin: FakePlugin = field(default_factory=FakePlugin)
    configured: dict[WorkspaceId, set[str]] = field(default_factory=lambda: {WS: {"fake"}})
    doc_cache: dict[tuple[WorkspaceId, str, str, str], Vector] = field(default_factory=dict)
    query_cache: dict[tuple[WorkspaceId, str, str, str], Vector] = field(default_factory=dict)
    usage: list[tuple[WorkspaceId, UsageEntry]] = field(default_factory=list)
    sleeps: list[float] = field(default_factory=list)
    max_batch_retries: int = 5

    # catalog
    def all(self) -> list[EmbeddingPlugin]:
        return [self.plugin]

    def find(self, name: str) -> EmbeddingPlugin | None:
        return self.plugin if name == "fake" else None

    def service(self) -> EmbeddingService:
        outer = self

        class Credentials:
            def get(self, workspace_id: WorkspaceId, provider: str) -> Mapping[str, str] | None:
                return {"api_key": "k"} if provider in outer.configured.get(workspace_id, set()) else None

            def configured(self, workspace_id: WorkspaceId) -> set[str]:
                return outer.configured.get(workspace_id, set())

        class DocCache:
            def get_many(self, workspace_id: WorkspaceId, provider: str, model: str, hashes: Sequence[str]):
                return {
                    h: v
                    for (w, p, m, h), v in outer.doc_cache.items()
                    if (w, p, m) == (workspace_id, provider, model) and h in hashes
                }

            def put_many(self, workspace_id: WorkspaceId, provider: str, model: str, entries: Mapping[str, Vector]):
                for h, v in entries.items():
                    outer.doc_cache.setdefault((workspace_id, provider, model, h), v)

        class QueryCache:
            def get(self, workspace_id: WorkspaceId, provider: str, model: str, text_hash: str):
                return outer.query_cache.get((workspace_id, provider, model, text_hash))

            def put(self, workspace_id: WorkspaceId, provider: str, model: str, text_hash: str, vector: Vector):
                outer.query_cache[(workspace_id, provider, model, text_hash)] = vector

        class Ledger:
            def record(self, workspace_id: WorkspaceId, entry: UsageEntry) -> None:
                outer.usage.append((workspace_id, entry))

        return EmbeddingService(
            plugins=self,
            credentials=Credentials(),
            documents=DocCache(),
            queries=QueryCache(),
            usage=Ledger(),
            sleep=outer.sleeps.append,
            jitter=lambda: 1.0,
            max_batch_retries=outer.max_batch_retries,
        )


def test_vectors_are_unit_length_and_bad_vectors_fail() -> None:
    assert normalized([3.0, 4.0]) == (0.6, 0.8)
    for bad in ([], [0.0, 0.0], [math.nan, 1.0], [math.inf, 1.0]):
        with pytest.raises(EmbeddingError):
            normalized(bad)


def test_batches_respect_count_and_characters() -> None:
    assert batches(["a", "b", "c"], max_inputs=2, max_chars=100) == [[0, 1], [2]]
    assert batches(["aaaa", "bbbb", "cc"], max_inputs=10, max_chars=8) == [[0, 1], [2]]
    assert batches(["x" * 50, "y"], max_inputs=10, max_chars=10) == [[0], [1]]


def test_vector_bytes_round_trip() -> None:
    vector = normalized([1.0, 2.0, 2.0])
    assert unpack_vector(pack_vector(vector)) == pytest.approx(vector, rel=1e-6)


def test_documents_use_the_cache_and_only_bill_misses() -> None:
    fakes = Fakes()
    service = fakes.service()

    first = service.embed_documents(EmbedDocumentsRequest(WS, "fake", "m", ["aa", "bbb", "aa"], knowledge_base_id=KB))

    assert [c[0] for c in fakes.plugin.calls] == [["aa", "bbb"]]
    assert first.vectors[0] == first.vectors[2]
    assert all(math.isclose(math.fsum(x * x for x in v), 1.0) for v in first.vectors)
    assert (first.billed_tokens, first.cached) == (7, 0)
    assert [(w, e.purpose, e.input_tokens, e.knowledge_base_id) for w, e in fakes.usage] == [
        (WS, EmbeddingPurpose.DOCUMENT, 7, KB)
    ]

    second = service.embed_documents(EmbedDocumentsRequest(WS, "fake", "m", ["bbb", "cccc"]))

    assert [c[0] for c in fakes.plugin.calls][-1] == ["cccc"]
    assert (second.billed_tokens, second.cached) == (7, 1)
    assert second.vectors[0] == first.vectors[1]


def test_the_cache_is_per_workspace() -> None:
    fakes = Fakes(configured={WS: {"fake"}, OTHER_WS: {"fake"}})
    service = fakes.service()
    service.embed_documents(EmbedDocumentsRequest(WS, "fake", "m", ["secret text"]))

    other = service.embed_documents(EmbedDocumentsRequest(OTHER_WS, "fake", "m", ["secret text"]))

    assert (other.cached, len(fakes.plugin.calls)) == (0, 2)


def test_misses_are_sent_in_batches_each_billed() -> None:
    fakes = Fakes(plugin=FakePlugin(max_inputs=2))

    result = fakes.service().embed_documents(EmbedDocumentsRequest(WS, "fake", "m", ["a", "b", "c", "d", "e"]))

    assert [len(c[0]) for c in fakes.plugin.calls] == [2, 2, 1]
    assert (result.billed_tokens, len(fakes.usage)) == (21, 3)


def test_a_wrong_number_of_vectors_fails_and_caches_nothing() -> None:
    fakes = Fakes(plugin=FakePlugin(vectors=[[1.0, 0.0]]))

    with pytest.raises(EmbeddingError):
        fakes.service().embed_documents(EmbedDocumentsRequest(WS, "fake", "m", ["a", "b"]))
    assert fakes.doc_cache == {}


def test_progress_reports_cache_hits_duplicates_and_batches() -> None:
    fakes = Fakes(plugin=FakePlugin(max_inputs=2))
    service = fakes.service()
    service.embed_documents(EmbedDocumentsRequest(WS, "fake", "m", ["cached"]))

    seen: list[tuple[int, int]] = []
    service.embed_documents(
        EmbedDocumentsRequest(
            WS,
            "fake",
            "m",
            ["cached", "dup", "dup", "x", "y"],
            on_progress=lambda done, total: seen.append((done, total)),
        )
    )

    assert seen == [(1, 5), (4, 5), (5, 5)]


def test_batch_retries_rate_limits_and_honors_retry_after() -> None:
    fakes = Fakes(
        plugin=FakePlugin(
            max_inputs=2,
            failures=[
                EmbeddingError(ProviderErrorKind.RATE_LIMIT, "slow down", retry_after=12.0),
                EmbeddingError(ProviderErrorKind.UNAVAILABLE, "503"),
                None,
            ],
        )
    )

    result = fakes.service().embed_documents(EmbedDocumentsRequest(WS, "fake", "m", ["a", "b"]))

    assert len(result.vectors) == 2
    assert fakes.sleeps == [12.0, 4.0]
    assert len(fakes.plugin.calls) == 3


def test_permanent_errors_never_retry() -> None:
    for kind in (ProviderErrorKind.AUTH, ProviderErrorKind.QUOTA, ProviderErrorKind.INVALID_REQUEST):
        fakes = Fakes(plugin=FakePlugin(failures=[EmbeddingError(kind, "nope")]))
        with pytest.raises(EmbeddingError) as exc:
            fakes.service().embed_documents(EmbedDocumentsRequest(WS, "fake", "m", ["a"]))
        assert exc.value.kind is kind
        assert fakes.sleeps == []
        assert len(fakes.plugin.calls) == 1


def test_exhausting_retries_preserves_prior_batches_in_cache() -> None:
    fakes = Fakes(
        plugin=FakePlugin(
            max_inputs=1,
            failures=[
                None,
                EmbeddingError(ProviderErrorKind.RATE_LIMIT, "429"),
                EmbeddingError(ProviderErrorKind.RATE_LIMIT, "429"),
                EmbeddingError(ProviderErrorKind.RATE_LIMIT, "429"),
            ],
        ),
        max_batch_retries=2,
    )

    with pytest.raises(EmbeddingError) as exc:
        fakes.service().embed_documents(EmbedDocumentsRequest(WS, "fake", "m", ["first", "second"]))
    assert exc.value.kind is ProviderErrorKind.RATE_LIMIT
    assert fakes.sleeps == [2.0, 4.0]
    assert (WS, "fake", "m", text_hash("first")) in fakes.doc_cache
    assert (WS, "fake", "m", text_hash("second")) not in fakes.doc_cache


def test_retry_delay_clamps_retry_after() -> None:
    assert retry_delay_seconds(0, None, lambda: 1.0) == 2.0
    assert retry_delay_seconds(1, 0.2, lambda: 1.0) == 4.0
    assert retry_delay_seconds(0, 999.0, lambda: 1.0) == 60.0


def test_should_cancel_stops_between_batches_and_preserves_completed_cache() -> None:
    fakes = Fakes(plugin=FakePlugin(max_inputs=1))
    cancelled = False

    def on_progress(done: int, total: int) -> None:
        nonlocal cancelled
        del total
        if done >= 1:
            cancelled = True

    with pytest.raises(EmbeddingCancelledError):
        fakes.service().embed_documents(
            EmbedDocumentsRequest(
                WS,
                "fake",
                "m",
                ["first", "second", "third"],
                on_progress=on_progress,
                should_cancel=lambda: cancelled,
            )
        )

    assert [c[0] for c in fakes.plugin.calls] == [["first"]]
    assert (WS, "fake", "m", text_hash("first")) in fakes.doc_cache
    assert (WS, "fake", "m", text_hash("second")) not in fakes.doc_cache


def test_should_cancel_aborts_retry_sleep_immediately() -> None:
    cancelled = False

    class CancellingPlugin(FakePlugin):
        def embed(self, credentials, model, texts, purpose):
            nonlocal cancelled
            cancelled = True
            return super().embed(credentials, model, texts, purpose)

    fakes = Fakes(plugin=CancellingPlugin(failures=[EmbeddingError(ProviderErrorKind.RATE_LIMIT, "429")]))

    with pytest.raises(EmbeddingCancelledError):
        fakes.service().embed_documents(EmbedDocumentsRequest(WS, "fake", "m", ["a"], should_cancel=lambda: cancelled))
    assert fakes.sleeps == []


def test_queries_are_cached_and_billed_once() -> None:
    fakes = Fakes()
    service = fakes.service()

    first = service.embed_query(WS, "fake", "m", "what is the leave policy?")
    second = service.embed_query(WS, "fake", "m", "what is the leave policy?")

    assert first.vectors == second.vectors
    assert (first.billed_tokens, second.billed_tokens, second.cached) == (7, 0, 1)
    assert [c[1] for c in fakes.plugin.calls] == [EmbeddingPurpose.QUERY]
    assert len(fakes.usage) == 1


def test_unavailable_providers() -> None:
    fakes = Fakes(configured={})
    service = fakes.service()

    assert service.availability(WS, "nope") is EmbeddingAvailability.UNSUPPORTED
    assert service.availability(WS, "fake") is EmbeddingAvailability.NOT_CONFIGURED
    with pytest.raises(EmbeddingUnavailableError):
        service.embed_query(WS, "fake", "m", "q")
    fakes.configured[WS] = {"fake"}
    assert service.availability(WS, "fake") is EmbeddingAvailability.READY
    assert [p.configured for p in service.list_providers(CALLER)] == [True]


def test_check_reports_the_dimension_or_the_problem() -> None:
    fakes = Fakes()
    service = fakes.service()

    assert service.check(CALLER, "fake", " m ").dimension == 2
    assert service.check(CALLER, "fake", "").error_kind is ProviderErrorKind.INVALID_REQUEST
    assert service.check(CALLER, "nope", "m").ok is False
    assert text_hash("a") == text_hash("a") != text_hash("b")
