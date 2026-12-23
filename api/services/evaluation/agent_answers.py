"""Ask an agent one question for an evaluation (spec P7-02, item 3).

The question runs as an ordinary chat run on the agent's hidden `evaluation` channel, in its own conversation, with
the prompt and model of the variant. Nobody chats there, so a tool call that needs approval is refused.
"""

import logging
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, replace

from enums.chat import MessageStatus
from services.chat.citations import without_citations
from services.chat.contracts import (
    ChatConfig,
    ConversationStore,
    NewRun,
    Owner,
    RunRecord,
    RunToolset,
    RunToolsets,
)
from services.chat.service import ChatRunService
from services.evaluation.run_contracts import AnswerResult, Variant
from services.retrieval.contracts import Requester

logger = logging.getLogger(__name__)

KNOWLEDGE_TOOLS = frozenset({"search_knowledge", "read_document_context"})
"""Tools that only read the agent's knowledge; they stay when an evaluation runs without tools."""
UNEXPECTED = "internal_error"


@dataclass(frozen=True, slots=True)
class VariantConfig:
    """`ChatConfigSource` that always answers with one variant. No prompt version: it may not be a published one."""

    variant: Variant

    def resolve(self, owner: Owner) -> ChatConfig:  # noqa: ARG002 - the port passes the owner
        return ChatConfig(
            prompt_template=self.variant.prompt,
            prompt_version=None,
            provider=self.variant.model.provider,
            model=self.variant.model.model,
        )


@dataclass(frozen=True, slots=True)
class KnowledgeToolsets:
    """`RunToolsets` without the tools that do more than read the agent's knowledge."""

    inner: RunToolsets

    @contextmanager
    def open(self, run: RunRecord, requester: Requester) -> Generator[RunToolset]:
        with self.inner.open(run, requester) as toolset:
            yield replace(toolset, tools=tuple(t for t in toolset.tools if t.name in KNOWLEDGE_TOOLS))


@dataclass(frozen=True, slots=True)
class AgentAnswers:
    chat: ChatRunService
    conversations: ConversationStore

    def ask(self, owner: Owner, scope: str, variant: Variant, question: str, *, use_tools: bool) -> AnswerResult:
        """Never raises for a run that fails: its error code is on the result. `scope` marks the conversation."""
        toolsets = self.chat.toolsets
        if toolsets is not None and not use_tools:
            toolsets = KnowledgeToolsets(toolsets)
        chat = replace(self.chat, configs=VariantConfig(variant), toolsets=toolsets, pauses=None, memory=None)
        conversation_id = self.conversations.start_conversation(owner, scope=scope)
        run_id = self.conversations.create_run(owner, conversation_id, NewRun(query=question, variables={}))
        try:
            chat.execute(run_id)
        except Exception:
            logger.exception("evaluation run %s failed unexpectedly", run_id)
            chat.fail_unexpectedly(run_id)
        run = chat.runs.load(run_id)
        return AnswerResult(error_code=UNEXPECTED) if run is None else _result(run)


def _result(run: RunRecord) -> AnswerResult:
    failed = run.status is not MessageStatus.SUCCEEDED
    return AnswerResult(
        answer=without_citations(run.answer, run.sources),
        contexts=tuple(source.content for source in run.sources),
        tools=tuple(call.tool for call in run.tool_calls),
        error_code=(run.error_code or UNEXPECTED) if failed else None,
        input_tokens=run.usage.input_tokens,
        output_tokens=run.usage.output_tokens,
        latency_ms=run.latency_ms,
    )
