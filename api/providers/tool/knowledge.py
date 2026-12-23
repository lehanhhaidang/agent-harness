"""Knowledge tool: let the agent search the app's knowledge bases itself (spec P3-02, item 10).

Invariant: the search goes through the same retrieval as automatic retrieval, with the run's
`ToolContext.requester`, so the tool finds nothing chat retrieval would not show. The chunks it
returns become message sources, so citations work as for automatic retrieval. The tool's
description for a run names the app's bases.
"""

from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass, field
from hashlib import sha256
from threading import Lock
from typing import Protocol
from unicodedata import normalize
from uuid import UUID

from pydantic import Field

from domain.prompts.citations import CITATION_GUIDANCE
from domain.prompts.knowledge import Passage, source_blocks
from libs.caller import AppId, WorkspaceId
from providers.tool.base import NativeToolPlugin, ToolArguments, parse_arguments, schema_of
from services.apps.contracts import AppNotFoundError
from services.chat.citations import ref_of
from services.chat.contracts import MessageSource, ToolOutcome
from services.knowledge.contracts import DocumentId
from services.retrieval.contracts import (
    AppRetrievalResult,
    DocumentContextRequest,
    KnowledgeBaseSummary,
    Requester,
    RetrievedChunk,
)
from services.tools.contracts import ToolContext, ToolHints, ToolInvocation, ToolPluginManifest, ToolSpec

NOTHING_FOUND = "Nothing in the knowledge base matches this search."
NO_KNOWLEDGE = "This app has no knowledge base to search."
DOCUMENT_UNAVAILABLE = "Document not found or not accessible."
MAX_TRACKED_RUNS = 256
DUPLICATE_QUERY_NOTICE = "Already searched for this query this turn. Use the previous results."
ALL_PASSAGES_ALREADY_SHOWN = (
    "All matching passages were already shown. Stop searching and answer from existing sources."
)
GENERAL_DESCRIPTION = (
    "Search this app's knowledge base. Use it when the knowledge given with the question "
    "is missing or not enough, for example for a follow-up or a different wording. Returns sources to cite. "
    "Run 1-2 focused searches. Stop and answer once the question is covered. Avoid unrelated subtopics. "
    "Use read_document_context for excerpts that cut off mid-passage."
)
READ_CONTEXT_DESCRIPTION = (
    "Read adjacent passages before and after a chunk returned by search_knowledge (using its doc_id and pos) "
    "when a scene, list, or explanation continues past the excerpt boundary."
)
MAX_CONTEXT_NEIGHBORS = 5
LISTED_BASES_MAX = 20
"""Bases named in the description; the tool still searches every base (spec P3-02, item 10)."""
BASE_DESCRIPTION_MAX_CHARS = 200


class AppKnowledgeSearch(Protocol):
    def retrieve_for_app(
        self, workspace_id: WorkspaceId, app_id: AppId, requester: Requester, query: str
    ) -> AppRetrievalResult:
        """Chunks from the app's knowledge bases, best first."""
        ...

    def readable_knowledge_bases(
        self, workspace_id: WorkspaceId, app_id: AppId, requester: Requester
    ) -> list[KnowledgeBaseSummary]:
        """The app's bases, in the app's order."""
        ...

    def read_document_context(self, request: DocumentContextRequest) -> list[RetrievedChunk]:
        """Neighboring top-level chunks of one document within the app's readable bases."""
        ...


class SearchKnowledgeArgs(ToolArguments):
    query: str = Field(min_length=1, max_length=1_000, description="What to look for, as a short question.")


class ReadDocumentContextArgs(ToolArguments):
    document_id: UUID = Field(description="The doc_id attribute from a previously returned <source> tag.")
    position: int = Field(ge=1, description="The pos attribute (1-based chunk position) from that <source> tag.")
    before: int = Field(
        default=1,
        ge=0,
        le=MAX_CONTEXT_NEIGHBORS,
        description="Number of preceding passages to read (0 to 5).",
    )
    after: int = Field(
        default=2,
        ge=0,
        le=MAX_CONTEXT_NEIGHBORS,
        description="Number of following passages to read (0 to 5).",
    )


MANIFEST = ToolPluginManifest(
    name="knowledge",
    label="Knowledge",
    description="Let the agent search this app's knowledge bases, with the same access rules as chat.",
    credential_schema=(),
    tools=(
        ToolSpec(
            name="search_knowledge",
            label="Search knowledge",
            description="Searches the app's knowledge bases with the user's access.",
            model_description=GENERAL_DESCRIPTION,
            parameters=schema_of(SearchKnowledgeArgs),
            hints=ToolHints(read_only=True),
        ),
        ToolSpec(
            name="read_document_context",
            label="Read document context",
            description="Reads adjacent passages before and after a matched chunk within the same document.",
            model_description=READ_CONTEXT_DESCRIPTION,
            parameters=schema_of(ReadDocumentContextArgs),
            hints=ToolHints(read_only=True),
        ),
    ),
)


@dataclass
class _Seen:
    queries: set[str] = field(default_factory=set)
    passages: set[tuple[object, ...]] = field(default_factory=set)


def _key(chunk: RetrievedChunk) -> tuple[object, ...]:
    if chunk.segment_id is not None:
        return chunk.knowledge_base_id, chunk.segment_id
    return chunk.knowledge_base_id, chunk.document_name, sha256(chunk.content.encode()).digest()


class KnowledgeToolPlugin(NativeToolPlugin):
    def __init__(self, knowledge: AppKnowledgeSearch) -> None:
        super().__init__(
            MANIFEST,
            {
                "search_knowledge": self._search,
                "read_document_context": self._read_context,
            },
        )
        self._knowledge = knowledge
        self._lock = Lock()
        self._runs: OrderedDict[UUID, _Seen] = OrderedDict()

    def _seen(self, run_id: UUID) -> _Seen:
        """Caller holds the lock. Eviction only allows passages to be repeated."""
        if run_id in self._runs:
            self._runs.move_to_end(run_id)
        else:
            self._runs[run_id] = _Seen()
            if len(self._runs) > MAX_TRACKED_RUNS:
                self._runs.popitem(last=False)
        return self._runs[run_id]

    def model_description(self, tool: str, context: ToolContext) -> str:
        """List readable bases for `search_knowledge`; keep the fixed description for `read_document_context`."""
        if tool != "search_knowledge":
            return READ_CONTEXT_DESCRIPTION
        try:
            bases = self._knowledge.readable_knowledge_bases(context.workspace_id, context.app_id, context.requester)
        except AppNotFoundError:
            return GENERAL_DESCRIPTION
        return describe_search(bases)

    def _search(self, invocation: ToolInvocation) -> ToolOutcome:
        args = parse_arguments(SearchKnowledgeArgs, invocation.call.arguments)
        if isinstance(args, ToolOutcome):
            return args
        context = invocation.context
        query = " ".join(normalize("NFC", args.query).lower().split())
        with self._lock:
            seen = self._seen(context.run_id)
            if query in seen.queries:
                return ToolOutcome.ok(DUPLICATE_QUERY_NOTICE)
            seen.queries.add(query)
        succeeded = False
        try:
            result = self._knowledge.retrieve_for_app(
                context.workspace_id, context.app_id, context.requester, args.query
            )
            succeeded = True
        finally:
            if not succeeded:
                with self._lock:
                    seen.queries.discard(query)
        if not result.searched:
            return ToolOutcome.ok(NO_KNOWLEDGE)
        if not result.chunks:
            return ToolOutcome.ok(NOTHING_FOUND)
        fresh = []
        with self._lock:
            for chunk in result.chunks:
                key = _key(chunk)
                if key not in seen.passages:
                    fresh.append(chunk)
                    seen.passages.add(key)
        if not fresh:
            return ToolOutcome.ok(ALL_PASSAGES_ALREADY_SHOWN)
        return _chunks_outcome(fresh, len(result.chunks) - len(fresh))

    def _read_context(self, invocation: ToolInvocation) -> ToolOutcome:
        args = parse_arguments(ReadDocumentContextArgs, invocation.call.arguments)
        if isinstance(args, ToolOutcome):
            return args
        context = invocation.context
        chunks = self._knowledge.read_document_context(
            DocumentContextRequest(
                workspace_id=context.workspace_id,
                app_id=context.app_id,
                requester=context.requester,
                document_id=DocumentId(args.document_id),
                position=args.position,
                before=args.before,
                after=args.after,
            )
        )
        if not chunks:
            return ToolOutcome.ok(DOCUMENT_UNAVAILABLE)
        with self._lock:
            self._seen(context.run_id).passages.update(map(_key, chunks))
        return _chunks_outcome(chunks)


def _chunks_outcome(chunks: Sequence[RetrievedChunk], omitted: int = 0) -> ToolOutcome:
    sources = tuple(
        MessageSource(
            position=0,
            knowledge_base_id=chunk.knowledge_base_id,
            document_id=chunk.document_id,
            document_name=chunk.document_name,
            segment_id=chunk.segment_id,
            page=chunk.page,
            score=chunk.score,
            content=chunk.content,
            segment_position=chunk.position if chunk.document_id is not None else None,
            heading=chunk.heading,
        )
        for chunk in chunks
    )
    text = source_blocks(
        [
            Passage(
                s.document_name,
                s.page,
                s.content,
                document_id=str(s.document_id) if s.document_id is not None else None,
                position=s.segment_position,
                ref=ref_of(s),
                section=s.heading,
            )
            for s in sources
        ]
    )
    text = f"{CITATION_GUIDANCE}\n\n{text}"
    if omitted:
        text += f"\n({omitted} matching passage(s) already returned earlier in this turn were omitted.)"
    return ToolOutcome.ok(text, sources=sources)


def describe_search(bases: Sequence[KnowledgeBaseSummary]) -> str:
    """`search_knowledge`'s description for a caller who may read `bases`, in the app's order.

    At most `LISTED_BASES_MAX` are named, each with its description cut at
    `BASE_DESCRIPTION_MAX_CHARS` (a base without one is named alone); the text then says how many
    more there are. No base keeps the general description.
    """
    if not bases:
        return GENERAL_DESCRIPTION
    lines = [f"- {_listed(base)}" for base in bases[:LISTED_BASES_MAX]]
    hidden = len(bases) - LISTED_BASES_MAX
    if hidden > 0:
        more = "1 more knowledge base is" if hidden == 1 else f"{hidden} more knowledge bases are"
        lines.append(f"{more} not listed here; the tool searches them too.")
    return "\n".join([GENERAL_DESCRIPTION, "", "It searches these knowledge bases together:", *lines])


def _listed(base: KnowledgeBaseSummary) -> str:
    """`Name: description` on one line; the description cut at the limit, with `…` where it was cut."""
    name = " ".join(base.name.split())
    description = " ".join(base.description.split())
    if not description:
        return name
    if len(description) > BASE_DESCRIPTION_MAX_CHARS:
        description = description[:BASE_DESCRIPTION_MAX_CHARS].rstrip() + "…"
    return f"{name}: {description}"
