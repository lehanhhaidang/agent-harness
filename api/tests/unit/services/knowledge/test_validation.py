"""Knowledge base settings validation."""

from uuid import uuid4

import pytest

from enums.knowledge import ParentMode
from services.external_knowledge.contracts import ExternalApiId
from services.knowledge.contracts import (
    EmbeddingChoice,
    ExternalSource,
    GeneralChunking,
    InvalidKnowledgeSettingsError,
    KnowledgeBaseSettings,
    ParentChildChunking,
    RetrievalSettings,
)
from services.knowledge.validation import check_settings


def test_defaults_are_valid_and_text_is_trimmed() -> None:
    checked = check_settings(KnowledgeBaseSettings(name="  HR docs ", description=" Policies "))

    assert (checked.name, checked.description) == ("HR docs", "Policies")
    assert checked.chunking == GeneralChunking(max_chars=500, overlap_chars=50)
    assert checked.retrieval == RetrievalSettings(top_k=4, vector_weight=0.7, score_threshold=None)


def test_parent_child_defaults_follow_paragraph_1024_and_512() -> None:
    assert ParentChildChunking() == ParentChildChunking(
        parent_mode=ParentMode.PARAGRAPH, parent_max_chars=1024, child_max_chars=512
    )


def test_embedding_needs_both_parts_or_neither() -> None:
    both_empty = check_settings(KnowledgeBaseSettings(name="KB", embedding=EmbeddingChoice(" ", "")))
    assert both_empty.embedding == EmbeddingChoice(None, None)
    with pytest.raises(InvalidKnowledgeSettingsError):
        check_settings(KnowledgeBaseSettings(name="KB", embedding=EmbeddingChoice("openai", None)))


@pytest.mark.parametrize(
    "settings",
    [
        KnowledgeBaseSettings(name="   "),
        KnowledgeBaseSettings(name="x" * 256),
        KnowledgeBaseSettings(name="KB", description="d" * 2001),
        KnowledgeBaseSettings(name="KB", chunking=GeneralChunking(max_chars=10)),
        KnowledgeBaseSettings(name="KB", chunking=GeneralChunking(max_chars=500, overlap_chars=500)),
        KnowledgeBaseSettings(name="KB", chunking=GeneralChunking(max_chars=5000)),
        KnowledgeBaseSettings(name="KB", chunking=ParentChildChunking(parent_max_chars=300, child_max_chars=400)),
        KnowledgeBaseSettings(name="KB", retrieval=RetrievalSettings(vector_weight=1.5)),
        KnowledgeBaseSettings(name="KB", retrieval=RetrievalSettings(top_k=0)),
        KnowledgeBaseSettings(name="KB", retrieval=RetrievalSettings(top_k=21)),
        KnowledgeBaseSettings(name="KB", retrieval=RetrievalSettings(score_threshold=1.2)),
        KnowledgeBaseSettings(name="KB", retrieval=RetrievalSettings(rerank_enabled=True)),
    ],
)
def test_invalid_settings_are_refused(settings: KnowledgeBaseSettings) -> None:
    with pytest.raises(InvalidKnowledgeSettingsError):
        check_settings(settings)


def test_an_external_base_keeps_only_name_retrieval_and_source() -> None:
    api_id = ExternalApiId(uuid4())
    settings = KnowledgeBaseSettings(
        name=" Ext ",
        chunking=GeneralChunking(max_chars=10),
        embedding=EmbeddingChoice(provider="openai", model=None),
        external=ExternalSource(api_id=api_id, knowledge_id=" hr-docs "),
    )

    checked = check_settings(settings)

    assert checked.external == ExternalSource(api_id=api_id, knowledge_id="hr-docs")
    assert (checked.name, checked.chunking, checked.embedding) == ("Ext", GeneralChunking(), EmbeddingChoice())
    with pytest.raises(InvalidKnowledgeSettingsError):
        check_settings(KnowledgeBaseSettings(name="Ext", external=ExternalSource(api_id=api_id, knowledge_id=" ")))
