"""Read the Setup Agent's shipped bundle: the prompt file, the tools' current definitions, and the guide pages.

The files are read once, when the bundle source is built; the native tools' definitions are read on first use, since
the tool catalog is complete only once startup finished. Every workspace gets the same bundle.
"""

import logging
from collections.abc import Callable, Collection, Sequence
from functools import cache
from pathlib import Path

from libs.caller import WorkspaceId
from services.setup_agent.contracts import GuidePage, SetupAgentBundle, ShippedTool
from services.tools.contracts import ToolDefinition

logger = logging.getLogger(__name__)


def bundle_source(
    prompt_file: Path,
    guide_dirs: Collection[Path],
    tool_names: Collection[str],
    definitions: Callable[[], Sequence[ToolDefinition]],
) -> Callable[[WorkspaceId], SetupAgentBundle]:
    """The first of `guide_dirs` that exists holds the guide's Markdown pages; none found ships no pages.

    `definitions` returns the native tools' definitions.
    """
    prompt = prompt_file.read_text(encoding="utf-8").strip()
    pages = _guide_pages(guide_dirs)
    names = frozenset(tool_names)

    @cache
    def shipped() -> SetupAgentBundle:
        tools = tuple(
            ShippedTool(name=d.name, fingerprint=d.fingerprint, source_id=d.plugin)
            for d in sorted(definitions(), key=lambda d: d.name)
            if d.name in names
        )
        return SetupAgentBundle(prompt=prompt, tools=tools, guide=pages)

    def bundle(workspace_id: WorkspaceId) -> SetupAgentBundle:
        del workspace_id  # the same for every workspace
        return shipped()

    return bundle


def _guide_pages(guide_dirs: Collection[Path]) -> tuple[GuidePage, ...]:
    for directory in guide_dirs:
        if directory.is_dir():
            return tuple(
                GuidePage(name=path.name, content=path.read_bytes())
                for path in sorted(directory.glob("*.md"))
                if path.name.lower() != "readme.md"
            )
    logger.warning("No user guide found in %s; the Setup Agent ships without one", [str(d) for d in guide_dirs])
    return ()
