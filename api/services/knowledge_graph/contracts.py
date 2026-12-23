"""Types and ports of the knowledge graph slice.

A graph belongs to one knowledge base and is off until an admin turns it on, because building it sends every
passage to a chat model. The engine keeps entities and relations; this slice decides which documents belong in
it and turns what the engine finds back into segments, so answers can cite them.
"""

from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from enum import StrEnum
from hashlib import sha256
from typing import Protocol

from libs.caller import WorkspaceId
from services.knowledge.contracts import DocumentId, EmbeddingChoice, KnowledgeBaseId, KnowledgeError, SegmentId
from services.retrieval.contracts import GraphSearchError, SearchScope

MAX_GUIDANCE_CHARS = 4_000


@dataclass(frozen=True, slots=True)
class GraphSettings:
    enabled: bool = False
    provider: str | None = None
    model: str | None = None
    """The chat model that reads the passages."""
    guidance: str = ""
    """What to look for, in the admin's words; empty uses the engine's general list."""

    @property
    def version(self) -> str:
        """Changes when a graph built with other settings would differ."""
        return sha256("\n".join((self.provider or "", self.model or "", self.guidance)).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class GraphSpace:
    """One knowledge base's graph, for one embedding model: vectors of two models never meet."""

    workspace_id: WorkspaceId
    knowledge_base_id: KnowledgeBaseId
    embedding: EmbeddingChoice
    dimension: int
    settings: GraphSettings

    @property
    def name(self) -> str:
        model = f"{self.embedding.provider}/{self.embedding.model}/{self.dimension}"
        return f"{self.knowledge_base_id.hex}_{sha256(model.encode()).hexdigest()[:8]}"


@dataclass(frozen=True, slots=True)
class GraphPassage:
    segment_id: SegmentId
    content: str


@dataclass(frozen=True, slots=True)
class BuildJob:
    space: GraphSpace
    document_id: DocumentId
    indexed_version: str
    passages: tuple[GraphPassage, ...]


@dataclass(frozen=True, slots=True)
class RemoveJob:
    """Take a document that no longer exists out of the graph."""

    space: GraphSpace
    document_id: DocumentId


@dataclass(frozen=True, slots=True)
class ClearJob:
    """The knowledge base is gone, or its embedding model changed: drop everything the engine keeps for it."""

    workspace_id: WorkspaceId
    knowledge_base_id: KnowledgeBaseId


GraphJob = BuildJob | RemoveJob | ClearJob


@dataclass(frozen=True, slots=True)
class BuildUsage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True, slots=True)
class GraphOverview:
    """What the settings page shows."""

    settings: GraphSettings
    ready: int = 0
    building: int = 0
    failed: int = 0
    waiting: int = 0
    """Documents that belong in the graph but are not in it yet."""
    outdated: int = 0
    """Built with another model or other guidance; only a rebuild refreshes them."""
    passages: int = 0
    """Passages in all documents: about how many model calls a full build takes."""
    passages_to_build: int = 0
    """Passages in the waiting, failed, and outdated documents."""
    error: str | None = None
    """The latest failure, safe to show."""


@dataclass(frozen=True, slots=True)
class PassageRef:
    """A passage as the engine names it: the document and the passage's place in what was built."""

    document_id: DocumentId
    index: int


@dataclass(frozen=True, slots=True)
class FoundRelation:
    source: str
    target: str
    description: str
    passages: tuple[PassageRef, ...]


class SyncOutcome(StrEnum):
    DONE = "done"
    MORE = "more"
    """One job was done; there may be another."""
    BUSY = "busy"
    """Another worker is building; try again later."""


# ---------- errors ----------


class InvalidGraphSettingsError(KnowledgeError):
    message = "Some knowledge graph settings are invalid."


class GraphEngineError(GraphSearchError):
    """The engine failed. `message` is safe to show to the admin."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


# ---------- ports ----------


class GraphStore(Protocol):
    def settings(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> GraphSettings:
        """The defaults (off) when never saved."""
        ...

    def save_settings(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, settings: GraphSettings) -> None: ...

    def overview(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> GraphOverview: ...

    def next_job(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> GraphJob | None:
        """What to do next to make the graph match the knowledge base, or None when it does."""
        ...

    def begin(self, job: BuildJob) -> None: ...

    def finish(self, job: BuildJob, usage: BuildUsage) -> None: ...

    def fail(self, job: BuildJob, message: str) -> None: ...

    def postpone(self, job: BuildJob) -> None:
        """The build was stopped because the document or the settings changed: it waits for a new one."""
        ...

    def forget(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId, document_id: DocumentId) -> None:
        """Remove the state of a document that left the graph."""
        ...

    def forget_all(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> None: ...

    def request_rebuild(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> None:
        """Make failed, unfinished, and outdated documents wait for a build again."""
        ...

    def wants(self, job: BuildJob) -> bool:
        """Whether the graph is still on and the document still has the content being built."""
        ...

    def live_passages(self, scope: SearchScope, refs: Sequence[PassageRef]) -> dict[PassageRef, "LivePassage"]:
        """The refs in `scope` whose document and segment are enabled and unchanged since they were built."""
        ...


@dataclass(frozen=True, slots=True)
class LivePassage:
    segment_id: SegmentId
    document_id: DocumentId
    document_name: str
    content: str
    position: int
    page: int | None
    heading: str


@dataclass(frozen=True, slots=True)
class GraphFindings:
    relations: tuple[FoundRelation, ...] = field(default_factory=tuple)
    """Most relevant first."""


class GraphEngine(Protocol):
    """Every method raises `GraphEngineError`."""

    def build(self, job: BuildJob, still_wanted: Callable[[], bool]) -> BuildUsage:
        """Add the document, replacing an earlier version. Stops early when `still_wanted` turns false."""
        ...

    def remove(self, space: GraphSpace, document_id: DocumentId) -> None:
        """No-op when the document is not in the graph."""
        ...

    def clear(self, kb_id: KnowledgeBaseId, *, keep: str | None = None) -> None:
        """Drop every space of the knowledge base except the one named `keep`."""
        ...

    def search(self, space: GraphSpace, query: str, limit: int) -> GraphFindings: ...


class GraphLock(Protocol):
    def hold(self) -> AbstractContextManager[bool]:
        """Yields whether the lock is held. One build at a time in the whole deployment."""
        ...


class GraphQueue(Protocol):
    def enqueue(self, workspace_id: WorkspaceId, kb_id: KnowledgeBaseId) -> None: ...


class GraphModels(Protocol):
    def configured_providers(self, workspace_id: WorkspaceId) -> set[str]: ...

    def require_model(self, workspace_id: WorkspaceId, provider: str | None, model: str | None) -> None:
        """Raises `ModelNotAvailableError` for a model of the managed provider that is not lent."""
        ...
