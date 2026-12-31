"""One entry point for every model call: mock fixtures or a live provider through LiteLLM."""

import asyncio
import hashlib
import json
import random
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from functools import lru_cache
from threading import BoundedSemaphore
from typing import Any
from uuid import uuid4

import httpx
import structlog
from pydantic import BaseModel, ValidationError

from . import mock
from .diagnostics import classify, report, trace
from .performance import meter
from .settings import API_ROOT, get_registry, get_settings, get_thresholds


class AgentError(RuntimeError):
    """A clean, user-readable station failure."""


class RecoverableError(AgentError):
    """A page-specific extraction or transient transport failure."""


class InvalidModelOutput(RecoverableError):
    """The model failed schema validation on both attempts."""


class TransientProviderError(RecoverableError):
    """The provider cannot currently complete the request."""
