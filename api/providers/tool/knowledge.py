"""Knowledge tool: let the agent search the app's knowledge bases itself (spec P3-02, item 10).

Invariant (central): the search uses the run caller's verified roles from `ToolContext.requester`,
exactly as automatic retrieval does, so the tool finds nothing chat retrieval would not show
that caller. The chunks it returns become message sources, so citations work as for automatic
retrieval.
"""

from typing import Protocol

from pydantic import Field

from domain.prompts.knowledge import Passage, source_blocks
from libs.caller import AppId, WorkspaceId
from providers.tool.base import NativeToolPlugin, ToolArguments, parse_arguments, schema_of
from services.chat.contracts import MessageSource, ToolOutcome
from services.retrieval.contracts import AppRetrievalResult, Requester
from services.tools.contracts import ToolHints, ToolInvocation, ToolPluginManifest, ToolSpec

NOTHING_FOUND = "Nothing in the knowledge base matches this search."
NO_KNOWLEDGE = "This app has no knowledge base to search."


class AppKnowledgeSearch(Protocol):
    def retrieve_for_app(
        self, workspace_id: WorkspaceId, app_id: AppId, requester: Requester, query: str
    ) -> AppRetrievalResult:
        """Chunks from the app's knowledge bases that one of the requester's roles may read, best first."""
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
            model_description="Search this app's knowledge base. Use it when the knowledge given with the question "
            "is missing or not enough, for example for a follow-up or a different wording. Returns numbered sources.",
            parameters=schema_of(SearchKnowledgeArgs),
            hints=ToolHints(read_only=True),
        ),
    ),
)


class KnowledgeToolPlugin(NativeToolPlugin):
    def __init__(self, knowledge: AppKnowledgeSearch) -> None:
        super().__init__(MANIFEST, {"search_knowledge": self._search})
        self._knowledge = knowledge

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
