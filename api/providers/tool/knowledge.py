"""Knowledge tool: let the agent search the app's knowledge bases itself (spec P3-02, item 10).

Invariant (central): the search uses the run caller's verified roles from `ToolContext.requester`,
exactly as automatic retrieval does, so the tool finds nothing chat retrieval would not show
that caller. The chunks it returns become message sources, so citations work as for automatic
retrieval. The tool's description for a run names only the bases that caller may read.
"""

from collections.abc import Sequence
from typing import Protocol

from pydantic import Field

from domain.prompts.knowledge import Passage, source_blocks
from libs.caller import AppId, WorkspaceId
from providers.tool.base import NativeToolPlugin, ToolArguments, parse_arguments, schema_of
from services.apps.contracts import AppNotFoundError
from services.chat.contracts import MessageSource, ToolOutcome
from services.retrieval.contracts import AppRetrievalResult, KnowledgeBaseSummary, Requester
from services.tools.contracts import ToolContext, ToolHints, ToolInvocation, ToolPluginManifest, ToolSpec

NOTHING_FOUND = "Nothing in the knowledge base matches this search."
NO_KNOWLEDGE = "This app has no knowledge base to search."
GENERAL_DESCRIPTION = (
    "Search this app's knowledge base. Use it when the knowledge given with the question "
    "is missing or not enough, for example for a follow-up or a different wording. Returns numbered sources."
)
LISTED_BASES_MAX = 20
"""Bases named in the description; the tool still searches every base (spec P3-02, item 10)."""
BASE_DESCRIPTION_MAX_CHARS = 200


class AppKnowledgeSearch(Protocol):
    def retrieve_for_app(
        self, workspace_id: WorkspaceId, app_id: AppId, requester: Requester, query: str
    ) -> AppRetrievalResult:
        """Chunks from the app's knowledge bases that one of the requester's roles may read, best first."""
        ...

    def readable_knowledge_bases(
        self, workspace_id: WorkspaceId, app_id: AppId, requester: Requester
    ) -> list[KnowledgeBaseSummary]:
        """The app's bases that one of the requester's roles may read (`SearchIndex.can_read`), in the app's order."""
        ...


class SearchKnowledgeArgs(ToolArguments):
    query: str = Field(min_length=1, max_length=1_000, description="What to look for, as a short question.")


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
    ),
)


class KnowledgeToolPlugin(NativeToolPlugin):
    def __init__(self, knowledge: AppKnowledgeSearch) -> None:
        super().__init__(MANIFEST, {"search_knowledge": self._search})
        self._knowledge = knowledge

    def model_description(self, tool: str, context: ToolContext) -> str:  # noqa: ARG002 - the plugin has one tool
        """The general description, followed by the bases the run's caller may read, when there are any.

        An app deleted while its run starts keeps the general description, so building the run's
        tools never fails on it (the search then finds nothing, as chat retrieval would).
        """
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
        result = self._knowledge.retrieve_for_app(context.workspace_id, context.app_id, context.requester, args.query)
        if not result.searched:
            return ToolOutcome.ok(NO_KNOWLEDGE)
        if not result.chunks:
            return ToolOutcome.ok(NOTHING_FOUND)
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
            )
            for chunk in result.chunks
        )
        text = source_blocks([Passage(s.document_name, s.page, s.content) for s in sources])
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
