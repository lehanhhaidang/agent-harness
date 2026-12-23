"""SQL implementation of `AppKnowledgeStore`: an app's knowledge bases and its retrieval settings.

Both the app and every knowledge base are looked up in the caller's workspace, so an app can
never be linked to another workspace's knowledge base.
"""

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from enums.knowledge import FusionMode, RetrievalMethod, RetrievalMode
from libs.caller import AppId, WorkspaceId
from models import App, AppKnowledgeBase, KnowledgeBase
from models import AppRetrievalSettings as AppRetrievalSettingsRow
from repositories.knowledge.property_json import conditions_json, conditions_of
from services.apps.contracts import AppNotFoundError
from services.knowledge.contracts import (
    AppKnowledge,
    AppRetrievalSettings,
    KnowledgeBaseId,
    KnowledgeBaseNotFoundError,
    PropertyFieldsChangedError,
)


class SqlAppKnowledgeStore:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sessions = session_factory

    def get_app_knowledge(self, workspace_id: WorkspaceId, app_id: AppId) -> AppKnowledge:
        with self._sessions() as session:
            _check_app(session, workspace_id, app_id)
            return _load(session, workspace_id, app_id)

    def set_app_knowledge(self, workspace_id: WorkspaceId, app_id: AppId, knowledge: AppKnowledge) -> AppKnowledge:
        with self._sessions.begin() as session:
            _check_app(session, workspace_id, app_id, lock=True)
            # Shared locks: a field cannot be removed between this check and the commit.
            rows = session.execute(
                select(KnowledgeBase.id, KnowledgeBase.property_fields)
                .where(
                    KnowledgeBase.workspace_id == workspace_id,
                    KnowledgeBase.id.in_(knowledge.knowledge_base_ids),
                )
                .order_by(KnowledgeBase.id)
                .with_for_update(read=True)
            )
            fields = {kb_id: {f["name"] for f in declared} for kb_id, declared in rows}
            if set(fields) != set(knowledge.knowledge_base_ids):
                raise KnowledgeBaseNotFoundError
            for kb_id, conditions in knowledge.filters.items():
                if not {c.field for c in conditions} <= fields[kb_id]:
                    raise PropertyFieldsChangedError
            session.execute(
                delete(AppKnowledgeBase).where(
                    AppKnowledgeBase.workspace_id == workspace_id, AppKnowledgeBase.app_id == app_id
                )
            )
            session.flush()
            for kb_id in knowledge.knowledge_base_ids:
                session.add(
                    AppKnowledgeBase(
                        workspace_id=workspace_id,
                        app_id=app_id,
                        knowledge_base_id=kb_id,
                        filters=conditions_json(knowledge.filters.get(kb_id, ())),
                    )
                )
            row = session.scalar(
                select(AppRetrievalSettingsRow).where(
                    AppRetrievalSettingsRow.workspace_id == workspace_id, AppRetrievalSettingsRow.app_id == app_id
                )
            )
            if row is None:
                row = AppRetrievalSettingsRow(workspace_id=workspace_id, app_id=app_id)
                session.add(row)
            row.settings = _settings_json(knowledge.retrieval)
            session.flush()
            return _load(session, workspace_id, app_id)


def _check_app(session: Session, workspace_id: WorkspaceId, app_id: AppId, *, lock: bool = False) -> None:
    statement = select(App.id).where(App.workspace_id == workspace_id, App.id == app_id)
    if session.scalar(statement.with_for_update() if lock else statement) is None:
        raise AppNotFoundError


def _load(session: Session, workspace_id: WorkspaceId, app_id: AppId) -> AppKnowledge:
    links = session.execute(
        select(AppKnowledgeBase.knowledge_base_id, AppKnowledgeBase.filters)
        .where(AppKnowledgeBase.workspace_id == workspace_id, AppKnowledgeBase.app_id == app_id)
        .order_by(AppKnowledgeBase.created_at, AppKnowledgeBase.id)
    ).all()
    settings = session.scalar(
        select(AppRetrievalSettingsRow.settings).where(
            AppRetrievalSettingsRow.workspace_id == workspace_id, AppRetrievalSettingsRow.app_id == app_id
        )
    )
    return AppKnowledge(
        knowledge_base_ids=tuple(KnowledgeBaseId(kb_id) for kb_id, _ in links),
        retrieval=_settings(settings or {}),
        filters={KnowledgeBaseId(kb_id): conditions_of(filters) for kb_id, filters in links if filters},
    )


def _settings_json(settings: AppRetrievalSettings) -> dict[str, Any]:
    return {
        "method": settings.method.value,
        "fusion_mode": settings.fusion_mode.value,
        "vector_weight": settings.vector_weight,
        "top_k": settings.top_k,
        "score_threshold": settings.score_threshold,
        "rerank_enabled": settings.rerank_enabled,
        "rerank_provider": settings.rerank_provider,
        "rerank_model": settings.rerank_model,
        "show_sources": settings.show_sources,
        "retrieval_mode": settings.retrieval_mode.value,
        "query_rewrite_enabled": settings.query_rewrite_enabled,
    }


def _settings(data: dict[str, Any]) -> AppRetrievalSettings:
    default = AppRetrievalSettings()
    threshold = data.get("score_threshold", default.score_threshold)
    raw_method = data.get("method")
    raw_fusion = data.get("fusion_mode")
    raw_mode = data.get("retrieval_mode")
    return AppRetrievalSettings(
        method=RetrievalMethod(raw_method) if raw_method is not None else default.method,
        fusion_mode=FusionMode(raw_fusion) if raw_fusion is not None else default.fusion_mode,
        vector_weight=float(data.get("vector_weight", default.vector_weight)),
        top_k=int(data.get("top_k", default.top_k)),
        score_threshold=None if threshold is None else float(threshold),
        rerank_enabled=bool(data.get("rerank_enabled", default.rerank_enabled)),
        rerank_provider=data.get("rerank_provider"),
        rerank_model=data.get("rerank_model"),
        show_sources=bool(data.get("show_sources", default.show_sources)),
        retrieval_mode=RetrievalMode(raw_mode) if raw_mode is not None else default.retrieval_mode,
        query_rewrite_enabled=bool(data.get("query_rewrite_enabled", default.query_rewrite_enabled)),
    )
