"""Relational storage. The event log is append-only and is the source for the live map."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from sqlalchemy import JSON, BigInteger, Engine, ForeignKey, Integer, String, Text, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .settings import get_settings


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON}


class Project(Base):
    __tablename__ = "projects"
    owner: Mapped[str | None] = mapped_column(String(64), index=True)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    client_name: Mapped[str] = mapped_column(String(120), default="")
    source: Mapped[dict[str, Any]]
    client_token: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Run(Base):
    __tablename__ = "runs"
    machine_ms: Mapped[int] = mapped_column(BigInteger, default=0)
    model_attempts: Mapped[int] = mapped_column(BigInteger, default=0)
    metered_responses: Mapped[int] = mapped_column(BigInteger, default=0)
    reported_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    initial_state: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|running|waiting|failed|completed
    options: Mapped[dict[str, Any]]
    station: Mapped[int | None]
    quest: Mapped[dict[str, Any]]
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class RunEvent(Base):
    __tablename__ = "run_events"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    type: Mapped[str] = mapped_column(String(40))
    data: Mapped[dict[str, Any]]
    ts: Mapped[str] = mapped_column(String(40), default=now)
    __table_args__ = {"sqlite_autoincrement": True}


class StateSnapshot(Base):
    __tablename__ = "state_snapshots"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    version: Mapped[int]
    station: Mapped[int | None]
    state: Mapped[dict[str, Any]]
    at: Mapped[str] = mapped_column(String(40), default=now)


class Brief(Base):
    __tablename__ = "briefs"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"))
    version: Mapped[int]
    markdown: Mapped[str] = mapped_column(Text)
    changelog: Mapped[dict[str, Any]]
    at: Mapped[str] = mapped_column(String(40), default=now)


class Gate(Base):
    __tablename__ = "gates"
    grant_token: Mapped[str | None] = mapped_column(String(64))
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    name: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(12), default="pending")
    payload: Mapped[dict[str, Any]]
    resolution: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    opened_at: Mapped[str] = mapped_column(String(40), default=now)
    resolved_at: Mapped[str | None] = mapped_column(String(40))


class Artifact(Base):
    __tablename__ = "artifacts"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    path: Mapped[str] = mapped_column(Text)
    at: Mapped[str] = mapped_column(String(40), default=now)


@lru_cache
def get_engine() -> Engine:
    url = get_settings().db_url
    if not url.startswith("sqlite"):
        return create_engine(url, pool_pre_ping=True)
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

    @event.listens_for(engine, "connect")
    def _pragmas(conn: Any, _: Any) -> None:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")

    return engine


@contextmanager
def session() -> Iterator[Session]:
    with sessionmaker(get_engine(), expire_on_commit=False)() as s:
        yield s
        s.commit()
