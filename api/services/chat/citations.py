"""An answer while it is written: which sources it cites, and the text readers see (spec P4-16)."""

from collections.abc import Iterable, Sequence
from dataclasses import replace
from operator import itemgetter

from domain.prompts.citations import replace_markers, source_ref, split_unfinished, without_unfinished_marker
from domain.prompts.knowledge import RelationFact
from services.chat.contracts import MessageSource
from services.chat.events import EXCERPT_CHARS, RetrievedSource
from services.retrieval.contracts import KnowledgeRelation


class CitedAnswer:
    """Turns the model's `[src:ID]` markers into `[1]`, `[2]`, … in the order the answer first uses the sources.

    Text may arrive cut anywhere: the start of a marker is held back until the rest is there. An id the run never
    gave the model is removed, also a miscopied one, and so is every marker when `visible` is false.
    """

    def __init__(self, text: str, sources: Sequence[MessageSource], *, visible: bool) -> None:
        self.text = text
        self.sources = tuple(sources)
        self._visible = visible
        self._held = ""
        self._announced = 0  # a resumed run tells its reader again: it may only read from here on

    def add_sources(self, found: Sequence[MessageSource]) -> None:
        self.sources = merged_sources(self.sources, found)

    def write(self, text: str) -> str:
        """Add what the model wrote and return what readers get now."""
        ready, held = split_unfinished(self._held + text)
        if held.isspace() and not self.sources:  # nothing to cite, so no marker can follow the space
            ready, held = ready + held, ""
        self._held = held
        return self._append(ready)

    def flush(self) -> str:
        """The rest, when the model stopped writing. A marker it left unfinished is removed."""
        held, self._held = self._held, ""
        return self._append(without_unfinished_marker(held))

    def newly_cited(self) -> list[RetrievedSource]:
        """All sources cited so far when there is one more than at the last call, else nothing."""
        cited = self._cited()
        if len(cited) == self._announced:
            return []
        self._announced = len(cited)
        return cited

    def _cited(self) -> list[RetrievedSource]:
        return shown_sources(self.sources) if self._visible else []

    def _append(self, text: str) -> str:
        start = len(self.text)
        shown = replace_markers(text, lambda refs, offset: self._cite(refs, start + offset))
        self.text += shown
        return shown

    def _cite(self, refs: Sequence[str], offset: int) -> str:
        written = ""
        for ref in dict.fromkeys(refs):
            index = next((i for i, source in enumerate(self.sources) if ref_of(source) == ref), None)
            if index is None:
                continue
            source = self.sources[index]
            number = source.cited or 1 + max((s.cited or 0 for s in self.sources), default=0)
            places = source.cited_at
            if self._visible:
                places = (*places, offset + len(written))
                written += f"[{number}]"
            changed = replace(source, cited=number, cited_at=places)
            self.sources = (*self.sources[:index], changed, *self.sources[index + 1 :])
        return written


def ref_of(source: MessageSource) -> str:
    return source_ref(source.knowledge_base_id, source.segment_id, source.document_name, source.content)


def without_citations(text: str, sources: Sequence[MessageSource]) -> str:
    """A stored answer for a reader that cannot show its sources, such as the model in a later turn."""
    places = sorted(((at, f"[{s.cited}]") for s in sources for at in s.cited_at), reverse=True)
    for at, marker in places:
        if text.startswith(marker, at):
            text = text[:at].rstrip(" \t") + text[at + len(marker) :]
    return text


def merged_sources(current: Sequence[MessageSource], found: Sequence[MessageSource]) -> tuple[MessageSource, ...]:
    """`current` followed by the chunks of `found` it does not hold yet, numbered on from the last position.

    A chunk is the same when it has the same knowledge base and segment, or, for external records
    without a segment, the same knowledge base, document name, and content.
    """
    seen = {_source_key(source) for source in current}
    merged = list(current)
    for source in found:
        key = _source_key(source)
        if key in seen:
            continue
        seen.add(key)
        merged.append(replace(source, position=len(merged) + 1))
    return tuple(merged)


def _source_key(source: MessageSource) -> tuple[object, ...]:
    if source.segment_id is not None:
        return (source.knowledge_base_id, source.segment_id)
    return (source.knowledge_base_id, source.document_name, source.content)


def shown_sources(sources: Sequence[MessageSource]) -> list[RetrievedSource]:
    """The sources an answer cites, as end users see them: numbered as in the text, an excerpt instead of the chunk."""
    cited = sorted(((s.cited, s) for s in sources if s.cited is not None), key=itemgetter(0))
    return [
        RetrievedSource(
            position=number,
            knowledge_base_id=source.knowledge_base_id,
            document_id=source.document_id,
            document_name=source.document_name,
            segment_id=source.segment_id,
            page=source.page,
            score=source.score,
            excerpt=source.content[:EXCERPT_CHARS],
            heading=source.heading,
        )
        for number, source in cited
    ]


def relation_facts(
    relations: Iterable[KnowledgeRelation], sources: Sequence[MessageSource]
) -> tuple[RelationFact, ...]:
    """The relations stated in `sources`, each with the ids to cite."""
    refs = {source.segment_id: ref_of(source) for source in sources if source.segment_id is not None}
    facts = []
    for relation in relations:
        stated_in = tuple(refs[segment_id] for segment_id in relation.segment_ids if segment_id in refs)
        if stated_in:
            facts.append(RelationFact(relation.source, relation.target, relation.description, stated_in))
    return tuple(facts)
