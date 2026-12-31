"""Structured operational events only. Never forward exception text or request payloads."""

import logging
import socket
import time
from contextvars import ContextVar
from typing import Any
from uuid import uuid4

import httpx

logger = logging.getLogger("factory.progress")


trace: ContextVar[dict[str, Any]] = ContextVar("trace")


def visit(run: str, station: int, branch: str | None = None) -> None:
    trace.set(dict(run=run, station=station, visit=uuid4().hex, branch=branch))


def report(event: str, **fields: Any) -> None:
    logger.info(event, extra={"progress": {"event": event, "monotonic": time.monotonic(), **trace.get({}), **fields}})


def classify(exc: BaseException) -> tuple[str, int | None]:
    status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    status = status if isinstance(status, int) and 100 <= status <= 599 else None
    cause: BaseException | None = exc
    for _ in range(12):
        if cause is None:
            break
        if isinstance(cause, ImportError):
            if "socksio" in str(cause).lower():
                return "missing_socksio", None
            return "missing_dependency", None
        if isinstance(cause, socket.gaierror):
            return "dns", None
        if isinstance(cause, (httpx.TimeoutException, TimeoutError)) or "Timeout" in type(cause).__name__:
            return "timeout", None
        cause = cause.__cause__ or cause.__context__
    if isinstance(exc, (httpx.TransportError, ConnectionError)) or "Connection" in type(exc).__name__:
        return "connection", None
    if status:
        return {401: "authentication", 403: "forbidden", 429: "rate_limit", 408: "timeout"}.get(
            status, "server" if status >= 500 else "http_error"
        ), status
    return "provider_error", None
