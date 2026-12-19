"""Knowledge base settings validation."""

from uuid import uuid4

import pytest

from enums.knowledge import ParentMode
from services.external_knowledge.contracts import ExternalApiId
from services.knowledge.contracts import (
    AppRetrievalSettings,
    EmbeddingChoice,
    ExternalSource,
    GeneralChunking,
    InvalidKnowledgeSettingsError,
    KnowledgeBaseSettings,
    ParentChildChunking,
    RetrievalSettings,
)
from services.knowledge.validation import check_app_retrieval, check_retrieval, check_settings


def test_defaults_are_valid_and_text_is_trimmed() -> None:
    checked = check_settings(KnowledgeBaseSettings(name="  HR docs ", description=" Policies "))

    assert (checked.name, checked.description) == ("HR docs", "Policies")
    assert checked.chunking == GeneralChunking(max_chars=500, overlap_chars=50)
    assert check_retrieval(RetrievalSettings()) == RetrievalSettings(top_k=4, vector_weight=0.7, score_threshold=None)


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
    ],
)
def test_invalid_settings_are_refused(settings: KnowledgeBaseSettings) -> None:
    with pytest.raises(InvalidKnowledgeSettingsError):
        check_settings(settings)


@pytest.mark.parametrize(
    "retrieval",
    [
        RetrievalSettings(vector_weight=1.5),
        RetrievalSettings(top_k=0),
        RetrievalSettings(top_k=21),
        RetrievalSettings(score_threshold=1.2),
        RetrievalSettings(rerank_enabled=True),
    ],
)
def test_invalid_retrieval_settings_are_refused(retrieval: RetrievalSettings) -> None:
    with pytest.raises(InvalidKnowledgeSettingsError):
        check_retrieval(retrieval)


def test_invalid_app_retrieval_vector_weight_is_refused() -> None:
    with pytest.raises(InvalidKnowledgeSettingsError):
        check_app_retrieval(AppRetrievalSettings(vector_weight=1.2))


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
