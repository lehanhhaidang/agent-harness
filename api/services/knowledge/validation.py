"""Validation of knowledge base settings. Bounds are suggested limits, not product policy.

Sources: chunk defaults follow established platforms (general 500/50 characters; parent-child
by paragraph, parent 1024, child 512); 4000 is their ceiling on one segment. The `top_k`
ceiling of 20 is our own choice.
"""

from services.external_knowledge.contracts import MAX_KNOWLEDGE_ID_LENGTH
from services.knowledge.contracts import (
    AppRetrievalSettings,
    ChunkSettings,
    EmbeddingChoice,
    ExternalSource,
    GeneralChunking,
    InvalidKnowledgeSettingsError,
    KnowledgeBaseSettings,
    ParentChildChunking,
    RetrievalSettings,
)

NAME_MAX = 255
DESCRIPTION_MAX = 2000
MIN_CHUNK_CHARS = 50
MAX_CHUNK_CHARS = 4000
MAX_TOP_K = 20


def check_settings(settings: KnowledgeBaseSettings) -> KnowledgeBaseSettings:
    """Return normalized settings, or raise `InvalidKnowledgeSettingsError` naming the first problem."""
    name = settings.name.strip()
    if not name or len(name) > NAME_MAX:
        raise InvalidKnowledgeSettingsError(f"The name must have 1 to {NAME_MAX} characters.")
    description = settings.description.strip()
    if len(description) > DESCRIPTION_MAX:
        raise InvalidKnowledgeSettingsError(f"The description is longer than {DESCRIPTION_MAX} characters.")
    if settings.external is not None:
        knowledge_id = settings.external.knowledge_id.strip()
        if not knowledge_id or len(knowledge_id) > MAX_KNOWLEDGE_ID_LENGTH:
            raise InvalidKnowledgeSettingsError(
                f"The external knowledge id must have 1 to {MAX_KNOWLEDGE_ID_LENGTH} characters."
            )
        return KnowledgeBaseSettings(
            name=name,
            description=description,
            external=ExternalSource(api_id=settings.external.api_id, knowledge_id=knowledge_id),
        )
    return KnowledgeBaseSettings(
        name=name,
        description=description,
        chunking=check_chunking(settings.chunking),
        embedding=check_embedding(settings.embedding),
        reader=settings.reader,
        reader_fallback=settings.reader_fallback,
    )


def check_chunking(chunking: ChunkSettings) -> ChunkSettings:
    if isinstance(chunking, GeneralChunking):
        _check_size("Chunk size", chunking.max_chars)
        if not 0 <= chunking.overlap_chars < chunking.max_chars:
            raise InvalidKnowledgeSettingsError("The overlap must be at least 0 and smaller than the chunk size.")
        return chunking
    _check_parent_child(chunking)
    return chunking


def _check_parent_child(chunking: ParentChildChunking) -> None:
    _check_size("Parent chunk size", chunking.parent_max_chars)
    _check_size("Child chunk size", chunking.child_max_chars)
    if chunking.child_max_chars > chunking.parent_max_chars:
        raise InvalidKnowledgeSettingsError("Child chunks cannot be larger than parent chunks.")


def _check_size(label: str, value: int) -> None:
    if not MIN_CHUNK_CHARS <= value <= MAX_CHUNK_CHARS:
        raise InvalidKnowledgeSettingsError(
            f"{label} must be between {MIN_CHUNK_CHARS} and {MAX_CHUNK_CHARS} characters."
        )


def check_embedding(embedding: EmbeddingChoice) -> EmbeddingChoice:
    """Both set or both empty. Which providers exist is checked once embedding plugins exist (P1 step 3)."""
    provider = (embedding.provider or "").strip() or None
    model = (embedding.model or "").strip() or None
    if (provider is None) != (model is None):
        raise InvalidKnowledgeSettingsError("Choose both an embedding provider and a model, or neither.")
    return EmbeddingChoice(provider=provider, model=model)


def _check_rerank(enabled: bool, provider: str | None, model: str | None) -> tuple[str | None, str | None]:
    clean_provider = (provider or "").strip() or None
    clean_model = (model or "").strip() or None
    if enabled and (clean_provider is None or clean_model is None):
        raise InvalidKnowledgeSettingsError("Choose both a rerank provider and a model to enable reranking.")
    if (clean_provider is None) != (clean_model is None):
        raise InvalidKnowledgeSettingsError("Choose both a rerank provider and a model, or neither.")
    return clean_provider, clean_model


def check_retrieval(retrieval: RetrievalSettings) -> RetrievalSettings:
    if not 0.0 <= retrieval.vector_weight <= 1.0:
        raise InvalidKnowledgeSettingsError("The vector weight must be between 0 and 1.")
    if not 1 <= retrieval.top_k <= MAX_TOP_K:
        raise InvalidKnowledgeSettingsError(f"Top K must be between 1 and {MAX_TOP_K}.")
    if retrieval.score_threshold is not None and not 0.0 <= retrieval.score_threshold <= 1.0:
        raise InvalidKnowledgeSettingsError("The score threshold must be between 0 and 1.")
    provider, model = _check_rerank(retrieval.rerank_enabled, retrieval.rerank_provider, retrieval.rerank_model)
    return RetrievalSettings(
        method=retrieval.method,
        fusion_mode=retrieval.fusion_mode,
        vector_weight=retrieval.vector_weight,
        top_k=retrieval.top_k,
        score_threshold=retrieval.score_threshold,
        rerank_enabled=retrieval.rerank_enabled,
        rerank_provider=provider,
        rerank_model=model,
    )


def check_app_retrieval(retrieval: AppRetrievalSettings) -> AppRetrievalSettings:
    if not 0.0 <= retrieval.vector_weight <= 1.0:
        raise InvalidKnowledgeSettingsError("The vector weight must be between 0 and 1.")
    if not 1 <= retrieval.top_k <= MAX_TOP_K:
        raise InvalidKnowledgeSettingsError(f"Top K must be between 1 and {MAX_TOP_K}.")
    if retrieval.score_threshold is not None and not 0.0 <= retrieval.score_threshold <= 1.0:
        raise InvalidKnowledgeSettingsError("The score threshold must be between 0 and 1.")
    provider, model = _check_rerank(retrieval.rerank_enabled, retrieval.rerank_provider, retrieval.rerank_model)
    return AppRetrievalSettings(
        method=retrieval.method,
        fusion_mode=retrieval.fusion_mode,
        vector_weight=retrieval.vector_weight,
        top_k=retrieval.top_k,
        score_threshold=retrieval.score_threshold,
        rerank_enabled=retrieval.rerank_enabled,
        rerank_provider=provider,
        rerank_model=model,
        show_sources=retrieval.show_sources,
        retrieval_mode=retrieval.retrieval_mode,
        query_rewrite_enabled=retrieval.query_rewrite_enabled,
    )
