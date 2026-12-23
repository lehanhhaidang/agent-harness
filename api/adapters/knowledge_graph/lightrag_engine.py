"""`GraphEngine` on LightRAG (`lightrag-hku`), used as a library.

LightRAG extracts entities and relations with a chat model, merges what several passages say about the same thing,
and stores both as vectors and as a graph. Its tables live in the `knowledge_graph` schema of our own database,
one LightRAG workspace per `GraphSpace`, so no other service is needed.

- LightRAG is asynchronous and shares one connection pool per process, bound to an event loop. Everything
  therefore runs on one background loop, started on first use (after a worker process forked).
- It is imported on first use: it is slow to load, and most deployments never turn a graph on.
- Passages keep their place: a passage is `<document id>-chunk-<place>` to LightRAG.
- Model and embedding calls go through our own providers, so credentials and outbound rules are the usual ones.
"""

import asyncio
import logging
import os
import re
import tempfile
import threading
from collections.abc import Awaitable, Callable, Coroutine, Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from libs.caller import WorkspaceId
from services.embeddings.contracts import (
    EmbeddedTexts,
    EmbeddingError,
    EmbeddingUnavailableError,
    EmbedDocumentsRequest,
)
from services.knowledge.contracts import DocumentId, KnowledgeBaseId
from services.knowledge_graph.contracts import (
    BuildJob,
    BuildUsage,
    FoundRelation,
    GraphEngineError,
    GraphFindings,
    GraphSpace,
    PassageRef,
)

logger = logging.getLogger(__name__)

SCHEMA = "knowledge_graph"
SEARCH_TIMEOUT_SECONDS = 30.0
CLEANUP_TIMEOUT_SECONDS = 30 * 60.0
MODEL_CONCURRENCY = 4
POOL_CONNECTIONS = 5
CHARS_PER_TOKEN = 3
"""LightRAG's limits are in tokens and `_CharTokenizer` counts characters, so its defaults are scaled by this."""
MAX_PASSAGE_CHARS = 32_000
MAX_DESCRIPTION_CHARS = 600
SAME_LANGUAGE = "the language of the input text"

UNREACHABLE = "The knowledge graph could not be reached. Try again later."
FAILED = "The model could not read this document for the graph. Try building it again."
STOPPED = "Building the graph was stopped."

_CHUNK_ID = re.compile(r"^(?P<document>[0-9a-f-]{36})-chunk-(?P<index>\d+)$")
_FIELD_SEPARATOR = "<SEP>"

type Embed = Callable[[Sequence[str]], EmbeddedTexts]
type Ask = Callable[[str, str], Awaitable[str]]


@dataclass(frozen=True, slots=True)
class DatabaseAddress:
    host: str
    port: int
    user: str
    password: str
    database: str


@dataclass(frozen=True, slots=True)
class Reply:
    text: str
    input_tokens: int
    output_tokens: int


class PassageReader(Protocol):
    def ask(self, space: GraphSpace, system_prompt: str, prompt: str) -> Reply:
        """One call to the space's chat model. Raises `GraphEngineError`."""
        ...


class SpaceEmbedder(Protocol):
    def embed_documents(self, request: EmbedDocumentsRequest) -> EmbeddedTexts: ...

    def embed_query(self, workspace_id: WorkspaceId, provider: str, model: str, text: str) -> EmbeddedTexts: ...


class LightRagEngine:
    def __init__(
        self,
        database: DatabaseAddress,
        session_factory: sessionmaker[Session],
        reader: PassageReader,
        embedder: SpaceEmbedder,
    ) -> None:
        self._database = database
        self._sessions = session_factory
        self._reader = reader
        self._embedder = embedder
        self._loop: asyncio.AbstractEventLoop | None = None
        self._starting = threading.Lock()
        self._folder: str | None = None

    # ---------- GraphEngine ----------

    def build(self, job: BuildJob, still_wanted: Callable[[], bool]) -> BuildUsage:
        return self._run(self._build(job, still_wanted), timeout=None)

    def remove(self, space: GraphSpace, document_id: DocumentId) -> None:
        async def ask(system_prompt: str, prompt: str) -> str:
            return (await asyncio.to_thread(self._reader.ask, space, system_prompt, prompt)).text

        async def work() -> None:
            rag = await self._open(space, self._documents_embedder(space), ask)
            try:
                await _delete(rag, document_id, forget_replies=True)
            finally:
                await rag.finalize_storages()

        self._run(work(), CLEANUP_TIMEOUT_SECONDS)

    def clear(self, kb_id: KnowledgeBaseId, *, keep: str | None = None) -> None:
        with self._sessions.begin() as session:
            tables = session.scalars(
                text(
                    "SELECT c.table_name FROM information_schema.columns c"
                    " WHERE c.table_schema = :schema AND c.column_name = 'workspace'"
                ),
                {"schema": SCHEMA},
            ).all()
            for table in tables:
                session.execute(
                    text(
                        f'DELETE FROM {SCHEMA}."{table}" WHERE starts_with(workspace, :prefix) AND workspace <> :keep'
                    ),
                    {"prefix": f"{kb_id.hex}_", "keep": keep or ""},
                )

    def search(self, space: GraphSpace, query: str, limit: int) -> GraphFindings:
        return self._run(self._search(space, query, limit), SEARCH_TIMEOUT_SECONDS)

    # ---------- LightRAG ----------

    async def _build(self, job: BuildJob, still_wanted: Callable[[], bool]) -> BuildUsage:
        used = [0, 0]
        problems: list[str] = []

        async def ask(system_prompt: str, prompt: str) -> str:
            if not await asyncio.to_thread(still_wanted):
                raise GraphEngineError(STOPPED)
            try:
                reply = await asyncio.to_thread(self._reader.ask, job.space, system_prompt, prompt)
            except GraphEngineError as error:
                problems.append(error.message)
                raise
            used[0] += reply.input_tokens
            used[1] += reply.output_tokens
            return reply.text

        rag = await self._open(job.space, self._documents_embedder(job.space, problems), ask)
        try:
            await _delete(rag, job.document_id, forget_replies=False)
            passages = [p.content for p in job.passages]
            if passages:
                await _insert(rag, job.document_id, passages, problems)
        finally:
            await rag.finalize_storages()
        return BuildUsage(*used)

    async def _search(self, space: GraphSpace, query: str, limit: int) -> GraphFindings:
        from lightrag import QueryParam  # noqa: PLC0415 - see the module docstring
        from lightrag.query_validation import RAGQueryTooShortError  # noqa: PLC0415

        async def ask(system_prompt: str, prompt: str) -> str:  # noqa: ARG001 - searching never calls the model
            raise GraphEngineError(UNREACHABLE)

        rag = await self._open(space, self._query_embedder(space), ask)
        try:
            # The question itself stands in for both keyword lists, which LightRAG would otherwise ask a model for.
            param = QueryParam(
                mode="hybrid",
                ll_keywords=[query],
                hl_keywords=[query],
                top_k=limit,
                chunk_top_k=limit,
                enable_rerank=False,
            )
            answer = await rag.aquery_data(query, param)
        except RAGQueryTooShortError:
            return GraphFindings()
        finally:
            await rag.finalize_storages()
        return GraphFindings(tuple(_relations(answer.get("data", {}).get("relationships", ()))))

    async def _open(self, space: GraphSpace, embed: Embed, ask: Ask) -> Any:
        import numpy as np  # noqa: PLC0415
        from lightrag import LightRAG  # noqa: PLC0415
        from lightrag.utils import EmbeddingFunc, Tokenizer  # noqa: PLC0415

        async def embedding(texts: list[str], **_: object) -> Any:
            return np.array((await asyncio.to_thread(embed, texts)).vectors, dtype=np.float32)

        async def complete(prompt: str, system_prompt: str | None = None, **_: object) -> str:
            return await ask(system_prompt or "", prompt)

        if self._folder is None:
            self._folder = tempfile.mkdtemp(prefix="knowledge-graph-")
        addon: dict[str, object] = {"language": SAME_LANGUAGE}
        if space.settings.guidance:
            addon["entity_types_guidance"] = space.settings.guidance
        rag = LightRAG(
            working_dir=self._folder,
            workspace=space.name,
            kv_storage="PGKVStorage",
            vector_storage="PGVectorStorage",
            graph_storage="PGTableGraphStorage",
            doc_status_storage="PGDocStatusStorage",
            tokenizer=Tokenizer("characters", _CharTokenizer()),
            embedding_func=EmbeddingFunc(
                embedding_dim=space.dimension,
                max_token_size=MAX_PASSAGE_CHARS,
                func=embedding,
                model_name=f"e{space.name[-8:]}",
            ),
            llm_model_func=complete,
            llm_model_name=space.settings.model or "",
            llm_model_max_async=MODEL_CONCURRENCY,
            entity_extract_max_gleaning=0,
            chunk_token_size=MAX_PASSAGE_CHARS,
            chunk_overlap_token_size=0,
            summary_max_tokens=1_200 * CHARS_PER_TOKEN,
            summary_context_size=12_000 * CHARS_PER_TOKEN,
            max_entity_tokens=6_000 * CHARS_PER_TOKEN,
            max_relation_tokens=8_000 * CHARS_PER_TOKEN,
            max_total_tokens=30_000 * CHARS_PER_TOKEN,
            addon_params=addon,
        )
        await rag.initialize_storages()
        return rag

    # ---------- embedding ----------

    def _documents_embedder(self, space: GraphSpace, problems: list[str] | None = None) -> Embed:
        def embed(texts: Sequence[str]) -> EmbeddedTexts:
            request = EmbedDocumentsRequest(
                workspace_id=space.workspace_id,
                provider=space.embedding.provider or "",
                model=space.embedding.model or "",
                texts=list(texts),
                knowledge_base_id=space.knowledge_base_id,
            )
            try:
                return self._embedder.embed_documents(request)
            except (EmbeddingError, EmbeddingUnavailableError) as error:
                if problems is not None:
                    problems.append(error.message)
                raise GraphEngineError(error.message) from error

        return embed

    def _query_embedder(self, space: GraphSpace) -> Embed:
        """Queries go through the query cache, so the question embedded for the ordinary search is not paid twice."""
        provider, model = space.embedding.provider or "", space.embedding.model or ""

        def embed(texts: Sequence[str]) -> EmbeddedTexts:
            try:
                found = [self._embedder.embed_query(space.workspace_id, provider, model, t) for t in texts]
            except (EmbeddingError, EmbeddingUnavailableError) as error:
                raise GraphEngineError(error.message) from error
            return EmbeddedTexts([f.vectors[0] for f in found], sum(f.billed_tokens for f in found), 0)

        return embed

    # ---------- the loop ----------

    def _run[T](self, work: Coroutine[Any, Any, T], timeout: float | None) -> T:
        future = asyncio.run_coroutine_threadsafe(work, self._started())
        try:
            return future.result(timeout)
        except GraphEngineError:
            raise
        except Exception as error:
            # Adapter boundary: LightRAG and its drivers raise many types; the log keeps which.
            future.cancel()
            logger.exception("knowledge graph engine failed")
            raise GraphEngineError(UNREACHABLE) from error

    def _started(self) -> asyncio.AbstractEventLoop:
        with self._starting:
            if self._loop is None:
                loop = asyncio.new_event_loop()
                threading.Thread(target=loop.run_forever, name="knowledge-graph", daemon=True).start()
                try:
                    asyncio.run_coroutine_threadsafe(self._prepare(), loop).result(SEARCH_TIMEOUT_SECONDS)
                except Exception as error:
                    loop.call_soon_threadsafe(loop.stop)
                    logger.exception("knowledge graph engine did not start")
                    raise GraphEngineError(UNREACHABLE) from error
                self._loop = loop
            return self._loop

    async def _prepare(self) -> None:
        """Point LightRAG, which reads its database settings from the environment, at our database, and keep one
        reference to its pool: closing the last one would repeat the table checks on every search."""
        os.environ.update(
            POSTGRES_HOST=self._database.host,
            POSTGRES_PORT=str(self._database.port),
            POSTGRES_USER=self._database.user,
            POSTGRES_PASSWORD=self._database.password,
            POSTGRES_DATABASE=self._database.database,
            POSTGRES_MAX_CONNECTIONS=str(POOL_CONNECTIONS),
            POSTGRES_SERVER_SETTINGS=f"search_path={SCHEMA},public",
            POSTGRES_VECTOR_INDEX_TYPE="HNSW_HALFVEC",
        )
        from lightrag.kg.postgres_impl import ClientManager  # noqa: PLC0415

        logging.getLogger("lightrag").setLevel(logging.WARNING)
        await ClientManager.get_client(vector_storage="PGVectorStorage")


class _CharTokenizer:
    """One token per character. The usual tokenizer downloads its vocabulary, which a closed network refuses."""

    def encode(self, content: str) -> list[int]:
        return [ord(c) for c in content]

    def decode(self, tokens: list[int]) -> str:
        return "".join(map(chr, tokens))


async def _delete(rag: Any, document_id: DocumentId, *, forget_replies: bool) -> None:
    """`forget_replies` also drops the model's stored replies; kept, an unchanged passage is not paid for again."""
    result = await rag.adelete_by_doc_id(str(document_id), delete_llm_cache=forget_replies)
    if result.status not in ("success", "not_found"):
        logger.error("removing document %s from the graph failed: %s", document_id, result.message)
        raise GraphEngineError(UNREACHABLE)


async def _insert(rag: Any, document_id: DocumentId, passages: Sequence[str], problems: Sequence[str]) -> None:
    # The document's id is in the separator so that two documents with the same text are not taken for one.
    separator = f"\n=====[{document_id}]=====\n"
    content = separator.join((*passages, ""))
    name = str(document_id)
    await rag.ainsert(
        content, ids=[name], file_paths=[name], split_by_character=separator, split_by_character_only=True
    )
    state = await rag.doc_status.get_by_id(name)
    status = (state or {}).get("status")
    if getattr(status, "value", status) != "processed":
        logger.error("document %s did not enter the graph: %s", document_id, (state or {}).get("error_msg"))
        raise GraphEngineError(problems[0] if problems else FAILED)


def _relations(rows: Iterable[dict[str, Any]]) -> Iterable[FoundRelation]:
    for row in rows:
        description = " ".join(str(row.get("description") or "").replace(_FIELD_SEPARATOR, " ").split())
        yield FoundRelation(
            source=str(row.get("src_id") or ""),
            target=str(row.get("tgt_id") or ""),
            description=description[:MAX_DESCRIPTION_CHARS],
            passages=tuple(_refs(str(row.get("source_id") or ""))),
        )


def _refs(source_id: str) -> Iterable[PassageRef]:
    for name in source_id.split(_FIELD_SEPARATOR):
        found = _CHUNK_ID.match(name.strip())
        if found is not None:
            yield PassageRef(DocumentId(UUID(found["document"])), int(found["index"]))
