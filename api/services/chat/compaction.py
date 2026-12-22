"""Summarizing the older part of a long conversation (spec P4-15).

A summary is written after an answer, never before one, so nobody waits for it. Until it is saved, and whenever it
fails, the token budget alone decides what a prompt carries. Messages themselves never change.
"""

import logging
from dataclasses import dataclass

from services.chat.contracts import (
    ChatConfig,
    ChatConfigSource,
    ChatModelError,
    ChatNotConfiguredError,
    CompactionQueue,
    ConversationSummarizer,
    ModelCredentials,
    ModelWindows,
    RunId,
    RunRecord,
    RunStore,
    StoredSummary,
    SummaryStore,
    Turn,
)
from services.chat.memory import (
    MAX_TURNS,
    TokenCounter,
    memory_budget,
    remembered,
    shortened_summary,
    summary_budget,
    to_summarize,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _Plan:
    config: ChatConfig
    stored: StoredSummary | None
    turns: list[Turn]
    """Not empty: the turns the next summary takes over, oldest first."""
    budget: int
    window: int


@dataclass(frozen=True, slots=True)
class ConversationMemory:
    runs: RunStore
    summaries: SummaryStore
    configs: ChatConfigSource
    credentials: ModelCredentials
    windows: ModelWindows
    summarizer: ConversationSummarizer
    queue: CompactionQueue
    count_tokens: TokenCounter

    def recall(self, run: RunRecord, config: ChatConfig) -> tuple[str, list[Turn]]:
        """The summary, empty when there is none, and the turns it does not cover."""
        stored = self.summaries.get(run) if config.summarize_history else None
        if stored is None:
            return "", self.runs.history(run, MAX_TURNS)
        return stored.text, self.runs.history(run, MAX_TURNS, after=stored.covered_until)

    def consider(self, run: RunRecord) -> None:
        """Queue a summary when the conversation of `run`, which just succeeded, is filling its budget."""
        if run.parent_run_id is None and self._plan(run) is not None:
            self.queue.enqueue_compaction(run.run_id)

    def compact(self, run_id: RunId) -> None:
        """Safe to run twice: the save counts only if nobody else moved the summary on in between."""
        run = self.runs.load(run_id)
        plan = self._plan(run) if run is not None else None
        if run is None or plan is None:
            return
        config, stored = plan.config, plan.stored
        # Half of the window at most: turns pile up when earlier summaries failed.
        turns = remembered(plan.turns, None, plan.window // 2, self.count_tokens)
        try:
            written = self.summarizer.summarize(
                config,
                self.credentials.get(run.owner.workspace_id, config.provider),
                turns,
                previous=stored.text if stored else "",
                max_tokens=summary_budget(plan.budget),
            )
        except (ChatModelError, ChatNotConfiguredError) as error:
            logger.warning("no summary for conversation %s: %s", run.conversation_id, error)
            return
        covered_until = plan.turns[-1].run_id
        if not written.text.strip() or covered_until is None:
            return
        summary = StoredSummary(
            text=shortened_summary(written.text.strip(), plan.budget, self.count_tokens),
            covered_until=covered_until,
            input_tokens=written.input_tokens + (stored.input_tokens if stored else 0),
            output_tokens=written.output_tokens + (stored.output_tokens if stored else 0),
        )
        saved = self.summaries.save(run, summary, replaces=stored.covered_until if stored else None)
        logger.info("conversation %s: %d turns summarized, saved=%s", run.conversation_id, len(plan.turns), saved)

    def _plan(self, run: RunRecord) -> _Plan | None:
        try:
            config = self.configs.resolve(run.owner)
        except ChatNotConfiguredError:
            return None
        if not config.summarize_history:
            return None
        stored = self.summaries.get(run)
        turns = self.runs.history(run, MAX_TURNS, after=stored.covered_until if stored else None, settled=True)
        window = self.windows.window(run.owner.workspace_id, config.provider, config.model)
        budget = memory_budget(config.memory_tokens, window)
        carried = self.count_tokens(shortened_summary(stored.text, budget, self.count_tokens)) if stored else 0
        older = to_summarize(turns, carried, budget, self.count_tokens)
        return _Plan(config, stored, older, budget, window) if older else None
