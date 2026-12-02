"""Database engine and session factory, built once by the composition root."""

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


def build_engine(database_uri: str) -> Engine:
    return create_engine(database_uri, pool_pre_ping=True)


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Sessions keep loaded attributes after commit, because repositories map rows to records before returning."""
    return sessionmaker(bind=engine, expire_on_commit=False)
