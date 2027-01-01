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


class _MissingChoices(TransientProviderError):
    """The provider supplied no completion choices."""


class GenerationDeadline(RecoverableError):
    def __init__(self, category: str = "budget", status: int | None = None) -> None:
        self.category = category
        self.status = status
        super().__init__("Generation deadline reached. Retry this station.")


class ServiceUnavailable(RecoverableError):
    """The provider returned HTTP 503 after bounded retries."""


# Page fetches stay parallel. Admit one image request per process at a time.
_image_slot = BoundedSemaphore(1)
_image_cooldown: dict[str, float] = {}
_deadline: ContextVar[float | None] = ContextVar("generation_deadline", default=None)
_handoff_deadline: ContextVar[float | None] = ContextVar("handoff_deadline", default=None)
_HANDOFF_PROMPTS = {"slicer", "slice_repair", "implementation_review"}


def handoff_generation_seconds(state: dict[str, Any]) -> int:
    return 120 if state["meta"].get("efficient") else 180


@contextmanager
def handoff_budget(deadline: float) -> Iterator[None]:
    token = _handoff_deadline.set(deadline)
    try:
        yield
    finally:
        _handoff_deadline.reset(token)


def _request_settings(model: str) -> dict[str, Any]:
    # Keep full reasoning for difficult decisions, creative work and all independent QA.
    if _deadline.get() is None or model != "nvidia_nim/nvidia/nemotron-3.5-super-vl-120b-a12b":
        return {}
    routine = {
        "intake_extract",
        "gap_choice",
        "query_planner",
        "scout",
        "explorer",
        "synthesizer",
        "abstractor",
        "question_strategist",
        "merger",
        "writer",
        "prd_composer",
    }
    if trace.get({}).get("agent") in routine:
        return {"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}}
    return {}


@lru_cache
def prompt_version(name: str) -> int:
    files = sorted(
        (API_ROOT / "prompts").glob(f"{name}.v*.md"),
        key=lambda p: int(re.findall(r"\.v(\d+)\.md$", p.name)[0]),
    )
    if not files:
        raise AgentError(f"No prompt file for {name}")
    return int(files[-1].stem.rsplit(".v", 1)[1])


@lru_cache
def load_prompt(name: str) -> str:
    path = API_ROOT / "prompts" / f"{name}.v{prompt_version(name)}.md"
    shared = (API_ROOT / "prompts" / "_shared.md").read_text(encoding="utf-8")
    return f"{path.read_text(encoding='utf-8')}\n\n{shared}"


# Only known v3 checkpoints. Independent capability proofs are optional for
# existing inventories. Review still checks every retained citation.
_COMPATIBLE_MANIFEST_UPGRADES = {
    (previous, "1176bf53ee947de6518cfc370c9331b19c5d0d92299459015342c0407ddb7e11")
    for previous in (
        "683e76d2318f4663343425f69032463f4cdc7d3b05528a4418fbe4567fd39de1",
        "f9943f927ee15bc62fe30b6f637fcdcfd6209dc5d9db7c1348e94634c7022789",
        "7986dd84da5523cea3b3f75e0fd0fae327f6dccd5fffa3e6bd4fe0827ee58994",
        "e82a96ccde0466d24a23f08cd54fef04c2a8d94dd68d40ab050420f04cbf85eb",
    )
}
# This manifest only changes Station 23/24 contracts. Existing accepted
# requirements and persisted artifacts retain their schema.
_HANDOFF_MANIFEST = "424a856b89c63663e8390bce334c1974d535981574c823df8fd4a3241247180f"
_COMPATIBLE_MANIFEST_UPGRADES.update(
    (version, _HANDOFF_MANIFEST) for version in {item for pair in _COMPATIBLE_MANIFEST_UPGRADES for item in pair}
)
_SCENARIO_MANIFEST = "a7265c78a2d462b0e9baf93f8044458074a7d4fc1a8c797beff088acbe4ba71f"
_COMPATIBLE_MANIFEST_UPGRADES.update(
    (previous, _SCENARIO_MANIFEST)
    for previous in {version for pair in _COMPATIBLE_MANIFEST_UPGRADES for version in pair}
    | {_HANDOFF_MANIFEST, "4a10ed239a08303dc0723edb62d92ed0622964d411865b78338fec6d78ecaaaf"}
)


@lru_cache
def manifest() -> str:
    """Identify the exact prompt and schema build used by a checkpoint."""
    digest = hashlib.sha256((API_ROOT / "factory/schemas.py").read_bytes())
    for path in sorted((API_ROOT / "prompts").glob("*.md")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def ask[T: BaseModel](state: dict[str, Any], prompt: str, schema: type[T], inputs: dict[str, Any]) -> T:
    """Run one agent. Output is always validated against `schema`."""
    fast = bool(state["meta"].get("efficient"))
    token = trace.set({**trace.get({}), "agent": prompt, "call": uuid4().hex, "version": prompt_version(prompt)})
    try:
        report("agent.start", schema=schema.__name__, mode=state["meta"]["llm_mode"])
        handoff = _handoff_deadline.get() if prompt in _HANDOFF_PROMPTS else None
        deadline = (
            min(handoff, time.monotonic() + handoff_generation_seconds(state))
            if handoff is not None
            else (time.monotonic() + 120 if fast else None)
        )
        deadline_token = _deadline.set(deadline)
        try:
            return _dispatch(state, prompt, schema, inputs)
        except GenerationDeadline:
            report("generation.deadline", part=inputs.get("review_part", "full"))
            raise
        finally:
            _deadline.reset(deadline_token)
    finally:
        report("agent.end")
        trace.reset(token)


def _dispatch[T: BaseModel](state: dict[str, Any], prompt: str, schema: type[T], inputs: dict[str, Any]) -> T:
    if state["meta"]["llm_mode"] == "mock":
        return schema.model_validate(mock.respond(prompt, inputs, sample=state["meta"]["sample"]))
    if get_settings().mock_only:
        raise AgentError("Live runs are disabled in this demo.")
    station = {
        "intake_extract": "extractor",
        "gap_choice": "griller",
        "implementation_review": "handoff_qa",
        "slice_repair": "slicer",
    }.get(prompt, prompt)
    tier = next((s.tier for s in get_registry().stations if s.prompt == station), "mid")
    return _live(state, prompt, schema, inputs, tier)


def _compact_schema(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _compact_schema(v) for k, v in obj.items() if not (k == "title" and isinstance(v, str))}
    if isinstance(obj, list):
        return [_compact_schema(v) for v in obj]
    return obj


def _live[T: BaseModel](state: dict[str, Any], prompt: str, schema: type[T], inputs: dict[str, Any], tier: str) -> T:
    meta = state["meta"]
    previous, current = meta.get("manifest"), manifest()
    if previous != current:
        if meta.get("state_version") != 3 or (previous, current) not in _COMPATIBLE_MANIFEST_UPGRADES:
            raise AgentError("Prompt or schema version changed. Restore the pinned build to resume.")
        report("checkpoint.manifest_upgrade", previous=previous, current=current)
        meta.update(manifest=current, upgraded_from_manifest=previous)
    model = get_settings().model_for(tier)
    if not model:
        raise AgentError(f"Set MODEL_{tier.upper()} in .env to use live mode.")
    limit = get_thresholds()["run"]["max_cost_usd"]
    image = inputs.get("_image")
    data = json.dumps({k: v for k, v in inputs.items() if k != "_image"}, ensure_ascii=False, separators=(",", ":"))
    content: Any = f"<input>\n{data}\n</input>"
    if image:
        content = [{"type": "text", "text": content}, {"type": "image_url", "image_url": {"url": image}}]
    system = (
        f"{load_prompt(prompt)}\n\nReply with one JSON object that matches this schema, and nothing else:\n"
        f"{json.dumps(_compact_schema(schema.model_json_schema()), separators=(',', ':'))}"
    )
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system},
        {"role": "user", "content": content},
    ]
    report("payload", system_chars=len(system), data_chars=len(data), tier=tier)
    usage = state["meta"]["usage"]
    started = time.monotonic()
    for attempt in range(2):  # the first try plus one repair
        if usage["cost_usd"] >= limit:
            raise AgentError(f"This run reached its cost limit of ${limit}.")
        report("generation", agent=prompt, attempt=attempt + 1, repair=bool(attempt))
        try:
            text = _strip_fence(_complete(model, messages, usage))
        except GenerationDeadline as exc:
            # Render's default log level hides the detailed progress trace. Never log request content.
            structlog.get_logger().warning(
                "generation_deadline",
                run_id=trace.get({}).get("run"),
                station=trace.get({}).get("station"),
                agent=prompt,
                generation=attempt + 1,
                elapsed_s=round(time.monotonic() - started, 2),
                data_chars=len(data),
                system_chars=len(system),
                category=exc.category,
                status=exc.status,
            )
            raise
        except _MissingChoices:
            if prompt != "query_planner":
                raise
            text = ""
        try:
            result = schema.model_validate_json(text)
            if (
                prompt == "gap_analyst"
                and (quote := getattr(result, "failure_quote", None))
                and quote not in inputs.get("text", "")
            ):
                raise ValidationError.from_exception_data(
                    schema.__name__,
                    [
                        {
                            "type": "literal_error",
                            "loc": ("failure_quote",),
                            "input": None,
                            "ctx": {"expected": "a verbatim failure and recovery clause from text"},
                        }
                    ],
                )
            if (
                prompt == "gap_choice"
                and (pick := getattr(result, "gap_id", None)) is not None
                and pick not in {g["id"] for g in inputs["gaps"]}
            ):
                raise ValidationError.from_exception_data(
                    schema.__name__,
                    [
                        {
                            "type": "literal_error",
                            "loc": ("gap_id",),
                            "input": None,
                            "ctx": {"expected": "an available gap id or null"},
                        }
                    ],
                )
            wrapped = prompt == "explorer" and "properties" in json.loads(text)
            report("schema.valid", agent=prompt, attempt=attempt + 1, wrapper=wrapped)
            return result
        except ValidationError as exc:
            errors = exc.errors(include_input=False, include_context=False, include_url=False)
            kinds = sorted({e["type"] for e in errors})
            report("schema.invalid", agent=prompt, attempt=attempt + 1, errors=kinds)
            if attempt:
                raise InvalidModelOutput(f"{prompt} returned invalid data twice ({', '.join(kinds)})") from None
            messages += [
                {"role": "assistant", "content": text[:8000]},
                {
                    "role": "user",
                    "content": f"That was not valid. Fix these errors and resend all JSON:\n{str(errors)[:2000]}",
                },
            ]
    raise AgentError(f"The {prompt.replace('_', ' ')} agent returned invalid data twice.")


def _strip_fence(text: str) -> str:
    match = re.fullmatch(r"```(?:json)?\s*(.*?)```", text.strip(), re.S | re.I)
    return (match.group(1) if match else text).strip()


async def _complete_before_deadline(completion: Any, remaining: float, **kwargs: Any) -> Any:
    budget = asyncio.timeout(remaining)
    try:
        async with budget:
            return await completion(**kwargs)
    except TimeoutError:
        if budget.expired():
            raise GenerationDeadline() from None
        raise


def _complete(model: str, messages: list[dict[str, Any]], usage: dict[str, Any]) -> str:
    try:
        import litellm
    except ImportError as exc:
        raise AgentError("Live mode needs the 'live' extra. Run setup again.") from exc
    visual = any(isinstance(m.get("content"), list) for m in messages)
    json_mode = model.startswith("nvidia_nim/")
    for attempt in range(3):
        try:
            queued = time.monotonic()
            with _image_slot if visual else nullcontext():
                started = time.monotonic()
                if visual and _image_cooldown.get(model, 0) > started:
                    raise ServiceUnavailable("Image review cooling down after HTTP 503")
                deadline = _deadline.get()
                remaining = deadline - started if deadline is not None else 180.0
                if remaining < 1:
                    raise GenerationDeadline()
                meter(model_attempts=1)
                report(
                    "llm.request",
                    wait_s=started - queued,
                    attempt=attempt + 1,
                    model=model,
                    image=visual,
                    json_mode=json_mode,
                )
                kwargs = dict(
                    model=model,
                    messages=messages,
                    timeout=httpx.Timeout(remaining, connect=min(10, remaining), pool=min(10, remaining)),
                    **_request_settings(model),
                    num_retries=0,
                    **({"response_format": {"type": "json_object"}} if json_mode else {}),
                    drop_params=True,
                )
                if deadline is not None and trace.get({}).get("agent") in _HANDOFF_PROMPTS:
                    remaining = deadline - time.monotonic()
                    res = asyncio.run(_complete_before_deadline(litellm.acompletion, remaining, **kwargs))
                else:
                    res = litellm.completion(**kwargs)
            break
        except GenerationDeadline:
            report("llm.deadline", provider_s=time.monotonic() - started, attempt=attempt + 1)
            raise
        except RecoverableError:
            raise
        except Exception as exc:
            category, status = classify(exc)
            transient = category in {"dns", "timeout", "connection", "rate_limit"} or status in (500, 502, 503, 504)
            retry = transient and attempt < 2
            provider_s = time.monotonic() - started
            if status == 503 and visual:
                # Retry the complete image and schema prompt without provider-side JSON mode.
                # Pydantic still validates every response, including repairs.
                json_mode = False
            if not retry:
                report("llm.error", category=category, status=status, retry=False, provider_s=provider_s)
                if status == 503:
                    if visual and trace.get({}).get("run"):
                        _image_cooldown[model] = time.monotonic() + 60
                    raise ServiceUnavailable("Model server HTTP 503") from None
                error: type[AgentError] = AgentError
                if transient:
                    error = (
                        TransientProviderError if trace.get({}).get("agent") in _HANDOFF_PROMPTS else RecoverableError
                    )
                raise error(f"Model {category}" + (f" HTTP {status}" if status else "")) from None
            retry_after = getattr(getattr(exc, "response", None), "headers", {}).get("retry-after", "")
            delay = float(retry_after) if retry_after.isdigit() else 2**attempt + random.random()
            deadline = _deadline.get()
            # The next attempt requires at least one second after backoff.
            fits = deadline is None or time.monotonic() + delay <= deadline - 1
            report("llm.error", category=category, status=status, retry=delay <= 60 and fits, provider_s=provider_s)
            if delay > 60:
                raise RecoverableError("Provider requested a longer pause. Retry later.") from None
            if not fits:
                raise GenerationDeadline(category, status) from None
            time.sleep(delay)
    try:
        cost = float(litellm.completion_cost(res) or 0)
    except Exception:
        cost = 0.0
    if not cost:
        usage["unpriced_calls"] = usage.get("unpriced_calls", 0) + 1
    tokens = int(getattr(getattr(res, "usage", None), "total_tokens", 0) or 0)
    if tokens > 0:
        meter(reported_tokens=tokens, metered_responses=1)
    usage["tokens"] += tokens
    usage["cost_usd"] = round(usage["cost_usd"] + cost, 6)
    counts = getattr(res, "usage", None)
    report(
        "llm.response",
        provider_s=time.monotonic() - started,
        input_tokens=getattr(counts, "prompt_tokens", None),
        output_tokens=getattr(counts, "completion_tokens", None),
        tokens=tokens or None,
        cost_usd=cost or None,
    )
    if not getattr(res, "choices", None):
        raise _MissingChoices("Model returned no choices")
    return str(res.choices[0].message.content or "")
