"""Which tools an evaluated agent gets (spec P7-02, item 3)."""

from collections.abc import Generator
from contextlib import contextmanager
from typing import Any, cast

from services.chat.contracts import RunTool, RunToolset, ToolOutcome
from services.evaluation.agent_answers import KnowledgeToolsets


class _Toolsets:
    @contextmanager
    def open(self, *_: object) -> Generator[RunToolset]:
        names = ("search_knowledge", "send_message", "read_document_context")
        yield RunToolset(tuple(RunTool(n, "", {}, lambda _: ToolOutcome.ok("")) for n in names), max_tool_calls=7)


def test_without_tools_the_agent_only_reads_its_knowledge() -> None:
    with KnowledgeToolsets(cast(Any, _Toolsets())).open(cast(Any, None), cast(Any, None)) as toolset:
        assert [tool.name for tool in toolset.tools] == ["search_knowledge", "read_document_context"]
        assert toolset.max_tool_calls == 7
