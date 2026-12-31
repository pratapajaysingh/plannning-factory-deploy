"""Search and page capture behind small interfaces. Web content is always untrusted data."""

import base64
import html as html_module
import ipaddress
import json
import os
import re
import socket
import time
import urllib.robotparser
import uuid
from asyncio import CancelledError
from contextlib import suppress
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urljoin, urlparse

import httpx
import structlog

from .diagnostics import classify, report
from .llm import AgentError
from .settings import API_ROOT, get_settings, get_thresholds

log = structlog.get_logger()
USER_AGENT = "PlanningFactoryBot/0.1"
MAX_TEXT = 6_000
_INJECTION = re.compile(
    r"(ignore|disregard|forget)\b.{0,40}\b(instructions?|prompts?|rules)|system prompt|you are now|"
    r"</?(system|assistant|input)>|act as an? ",
    re.I,
)


def clean_untrusted(text: str) -> str:
    """Drop lines that look like instructions to a model, and cap the length."""
    kept = [ln for ln in text.splitlines() if ln.strip() and not _INJECTION.search(ln)]
    return "\n".join(kept)[:MAX_TEXT]


def _address_problem(url: str) -> str | None:
    try:
        parts = urlparse(url)
        host, port = parts.hostname, parts.port
    except ValueError:
        return "Invalid web address"
    if parts.scheme not in ("http", "https") or not host or parts.username or parts.password:
        return "Invalid web address"
    try:
        infos = socket.getaddrinfo(host, port or (443 if parts.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except OSError:
        return "Could not resolve the page host (DNS)"
    if not infos or any(not ipaddress.ip_address(i[4][0]).is_global for i in infos):
        return "Address resolves to a non-public endpoint"
    return None


def is_public_url(url: str) -> bool:
    """Only plain web addresses on public hosts. Blocks local and private network targets."""
    return _address_problem(url) is None


class SearchProvider(Protocol):
    def search(self, queries: list[str]) -> list[dict[str, str]]: ...


class BrowserProvider(Protocol):
    def capture(self, url: str, allowed_hosts: set[str]) -> dict[str, Any]: ...


class MockSearch:
    def search(self, queries: list[str]) -> list[dict[str, str]]:
        results = json.loads((API_ROOT / "fixtures/dog_groomer/search.json").read_text(encoding="utf-8"))
        assert isinstance(results, list)
        return results


class TavilySearch:
    def __init__(self, key: str) -> None:
        self.key = key
        self.failures: list[str] = []

    def search(self, queries: list[str]) -> list[dict[str, str]]:
        found: dict[str, dict[str, str]] = {}
        self.failures = []
        succeeded = 0
        with httpx.Client(timeout=20) as client:
            for index, q in enumerate(queries[:5], 1):
                for attempt in range(2):
                    report("search.request", query_index=index, attempt=attempt + 1)
                    try:
                        res = client.post(
                            "https://api.tavily.com/search",
                            headers={"Authorization": f"Bearer {self.key}"},
                            json={"query": q, "max_results": 6},
                        )
                        res.raise_for_status()
                        rows = res.json()["results"]
                        if not isinstance(rows, list):
                            raise ValueError("Search results must be a list")
                        succeeded += 1
                        report("search.response", query_index=index, status=res.status_code, results=len(rows))
                    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                        category, status = classify(exc)
                        retry = not attempt and (
                            isinstance(exc, httpx.TransportError) or status in (429, 500, 502, 503, 504)
                        )
                        report("search.error", query_index=index, category=category, status=status, retry=retry)
                        if retry:
                            time.sleep(1)
                            continue
                        self.failures.append(f"Search {category}" + (f" HTTP {status}" if status else ""))
                        if status in (401, 403):
                            if succeeded:
                                return list(found.values())
                            raise AgentError(self.failures[-1]) from None
                        break
                    for row in rows:
                        if not isinstance(row, dict):
                            continue
                        url, title, content = (row.get(k) for k in ("url", "title", "content"))
                        if not (isinstance(url, str) and isinstance(title, str) and isinstance(content, str)):
                            continue
                        found.setdefault(
                            url,
                            {
                                "name": clean_untrusted(title)[:80],
                                "url": url,
                                "snippet": clean_untrusted(content)[:400],
                            },
                        )
                    break
        if not succeeded and self.failures:
            raise AgentError(self.failures[0])
        return list(found.values())


class MockBrowser:
    def capture(self, url: str, allowed_hosts: set[str]) -> dict[str, Any]:
        pages = json.loads((API_ROOT / "fixtures/dog_groomer/pages.json").read_text(encoding="utf-8"))
        page = pages.get(url)
        if page is None:
            return {"access": "blocked", "reachable": False, "text": "", "palette": []}
        return {"access": "sample", "reachable": True, "palette_source": "computed_css", **page}


def robots_allow(url: str) -> bool | str:
    parts = urlparse(url)
    parser = urllib.robotparser.RobotFileParser()
    policy_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    for _ in range(6):
        try:
            res = httpx.get(policy_url, timeout=8, headers={"User-Agent": USER_AGENT}, follow_redirects=False)
        except httpx.HTTPError as exc:
            return f"Robots policy unavailable ({classify(exc)[0]})"
        if res.status_code not in (301, 302, 303, 307, 308):
            break
        location = res.headers.get("location")
        if not location:
            return "Robots policy unavailable (redirect missing a destination)"
        try:
            target = urljoin(policy_url, location)
            old, new = urlparse(policy_url), urlparse(target)
            same_origin = (new.scheme, new.hostname, new.port or (443 if new.scheme == "https" else 80)) == (
                old.scheme,
                old.hostname,
                old.port or (443 if old.scheme == "https" else 80),
            )
            secure_upgrade = (
                old.scheme == "http"
                and old.port in (None, 80)
                and new.scheme == "https"
                and new.port in (None, 443)
                and new.hostname == old.hostname
            )
        except ValueError:
            return "Robots policy unavailable (invalid redirect)"
        if not (same_origin or secure_upgrade) or _address_problem(target):
            return "Robots policy unavailable (redirect blocked by capture policy)"
        policy_url = target
    else:
        return "Robots policy unavailable (redirect limit reached)"
    if res.status_code in (401, 403, 451):
        return f"Robots policy access restricted (HTTP {res.status_code})"
    if res.status_code not in (200, 404, 410):
        return f"Robots policy unavailable (HTTP {res.status_code})"
    if res.status_code == 200 and (
        "text/html" in res.headers.get("content-type", "").lower()
        or res.text.lstrip().lower().startswith(("<!doctype html", "<html"))
    ):
        return "Robots policy unavailable (returned an HTML page)"
    parser.parse(res.text.splitlines() if res.status_code == 200 else [])
    return True if parser.can_fetch(USER_AGENT, url) else "Robots policy disallows this page"


def guard(url: str, allowed_hosts: set[str]) -> bool | str:
    try:
        host = urlparse(url).hostname
    except ValueError:
        return "Invalid web address"
    if host not in allowed_hosts:
        return "Navigation to an unapproved host"
    return _address_problem(url) or robots_allow(url)


BLOCKED: dict[str, Any] = {"access": "blocked", "reachable": False, "text": "", "palette": []}


def _blocked(reason: bool | str) -> dict[str, Any]:
    return {**BLOCKED, "error": reason} if isinstance(reason, str) else dict(BLOCKED)


def _http_failure(status: int) -> str:
    if status in (401, 403, 429, 451):
        return f"Website restricted access (HTTP {status})"
    return f"Website unavailable (HTTP {status})"


_ACCESS_SCREEN = re.compile(
    r"^(access denied|verify (you are|that you are) human|checking your browser|just a moment|"
    r"request blocked|attention required|forbidden|one moment)([ .!]|$)",
    re.I,
)


def _text_capture(text: str, title: str, url: str) -> dict[str, Any]:
    if _ACCESS_SCREEN.search(title) or _ACCESS_SCREEN.search(text):
        return _blocked("Website presented an access or verification screen")
    if not text or re.fullmatch(r"(loading|please wait|initializing)[ .…]*", text, re.I):
        return {**_blocked("No readable page content"), "reachable": True, "capture_status": "incomplete"}
    return {
        "access": "ok",
        "reachable": True,
        "text": text,
        "page_title": title,
        "palette": [],
        "capture_status": "text_only",
        "final_url": url,
    }


class HttpBrowser:
    """Plain page fetch with no scripts and redirects limited to approved hosts."""

    def capture(self, url: str, allowed_hosts: set[str]) -> dict[str, Any]:
        for _ in range(5):
            access = guard(url, allowed_hosts)
            if access is not True:
                return _blocked(access)
            try:
                with httpx.stream("GET", url, timeout=20, headers={"User-Agent": USER_AGENT}) as res:
                    if res.is_redirect and (location := res.headers.get("location")):
                        url = urljoin(url, location)
                        continue
                    if res.status_code != 200:
                        return _blocked(_http_failure(res.status_code))
                    body = bytearray()
                    for chunk in res.iter_bytes(65536):
                        if len(body) + len(chunk) > 2 * 1024**2:
                            return _blocked("Page exceeded the capture size limit")
                        body.extend(chunk)
                    html = body.decode("utf-8", errors="replace")
            except httpx.HTTPError as exc:
                return _blocked(f"Page request failed ({classify(exc)[0]})")
            break
        else:
            return _blocked("Page exceeded the redirect limit")
        try:
            import trafilatura

            text = trafilatura.extract(html) or ""
        except ImportError:
            text = re.sub(r"<(script|style).*?</\1>|<[^>]+>", " ", html, flags=re.S)
        title_match = re.search(r"<title\b[^>]*>(.*?)</title\s*>", html, flags=re.I | re.S)
        title = clean_untrusted(html_module.unescape(title_match[1]))[:150].strip() if title_match else ""
        return _text_capture(clean_untrusted(text).strip(), title, url)


_CSS_COLORS = """() => {
  const seen = {};
  for (const el of [...document.querySelectorAll('body, header, button, a, h1, section')].slice(0, 400)) {
    const s = getComputedStyle(el);
    for (const c of [s.backgroundColor, s.color]) {
      const m = c.match(/^rgb\\((\\d+), (\\d+), (\\d+)\\)$/);
      if (m) {
        const hex = '#' + m.slice(1).map(v => (+v).toString(16).padStart(2, '0')).join('');
        seen[hex] = (seen[hex] || 0) + 1;
      }
    }
  }
  return Object.entries(seen).sort((a, b) => b[1] - a[1]).map(e => e[0])
    .filter(h => !['#ffffff', '#000000'].includes(h)).slice(0, 5);
}"""


_RENDER_STATE = r"""() => {
  const main = document.querySelector('main, [role="main"], article') || document.body;
  const visible = el => {
    const box = el.getBoundingClientRect();
    const css = getComputedStyle(el);
    return box.width > 0 && box.height > 0 && css.visibility === 'visible' && Number(css.opacity) > 0 &&
      (!el.checkVisibility || el.checkVisibility({opacityProperty: true, visibilityProperty: true}));
  };
  const onScreen = el => {
    const box = el.getBoundingClientRect();
    return box.bottom > 0 && box.top < innerHeight && box.right > 0 && box.left < innerWidth;
  };
  const content = el => !el.closest('nav, footer, aside, [role="navigation"], [aria-hidden="true"]') &&
    (main !== document.body || !el.closest('header'));
  const blocks = Array.from(main.querySelectorAll('h1, h2, h3, p, li, td, figcaption, pre, label'))
    .filter(el => content(el) && visible(el));
  const text = (main === document.body ? blocks.map(el => el.innerText).join('\n') : main.innerText).trim();
  const front = blocks.filter(onScreen).map(el => el.innerText).join(' ').trim();
  const images = [...main.querySelectorAll('img')].filter(el => {
    const box = el.getBoundingClientRect();
    return box.width * box.height >= 3600 && content(el) && visible(el) && onScreen(el);
  });
  const loaded = images.filter(el => el.complete && el.naturalWidth > 0);
  const busy = [...document.querySelectorAll('[aria-busy="true"], [role="progressbar"]')]
    .some(el => visible(el) && onScreen(el));
  const blocksAccess = /^(access denied|verify (you are|that you are) human|checking your browser)([ .!]|$)/i;
  const challengeTitle = /^(just a moment|request blocked|attention required|forbidden|one moment)([ .!]|$)/i;
  const title = document.title.trim();
  const interstitial = blocksAccess.test(title) || challengeTitle.test(title) || blocksAccess.test(text);
  const meaningful = value => value.replace(/[^\p{L}\p{N}]/gu, '').length >= 24 &&
    !/^(loading|please wait|initializing)[ .…]*$/i.test(value);
  const browserReady = document.readyState === 'complete' && (!document.fonts || document.fonts.status === 'loaded');
  const visuallyReady = !busy && browserReady && images.length === loaded.length &&
    (meaningful(front) || loaded.some(el => el.getBoundingClientRect().width >= 160));
  return {text: !busy && !interstitial && meaningful(text) ? text.slice(0, 12000) : '',
          ready: !interstitial && visuallyReady, interstitial, title,
          signature: [front.slice(0, 300), ...loaded.map(el => el.currentSrc)].join('|')};
}"""


def _wait_for_render(page: Any, deadline: float, max_steps: int) -> dict[str, Any]:
    # Require multiple stable samples within a short window after navigation. Avoid network-idle
    # waits because polling pages can keep a connection open throughout an otherwise usable render.
    render_deadline = min(deadline, time.monotonic() + 8)
    signature = None
    stable = 0
    state: dict[str, Any] = {"text": "", "ready": False}
    for _ in range(max_steps):
        if time.monotonic() >= render_deadline:
            break
        state = page.evaluate(_RENDER_STATE)
        if state["interstitial"]:
            return state
        stable = stable + 1 if state["ready"] and state["signature"] == signature else 0
        if stable >= 2:
            return state
        signature = state["signature"]
        page.wait_for_timeout(500)
    return {**state, "ready": False}


class PlaywrightBrowser:
    """Screenshots and computed CSS. Capped steps and time, approved hosts only, no form input."""

    def __init__(self, out: Path) -> None:
        self.out = out

    def capture(self, url: str, allowed_hosts: set[str]) -> dict[str, Any]:
        try:
            from playwright.sync_api import Error, Route, sync_playwright
        except ModuleNotFoundError as exc:
            if exc.name not in {"playwright", "playwright.sync_api", "greenlet", "pyee"}:
                raise
            log.warning("browser_dependency_missing", module=exc.name, fallback="http", fix="make browser")
            return HttpBrowser().capture(url, allowed_hosts)

        access = guard(url, allowed_hosts)
        if access is not True:
            return _blocked(access)

        caps = get_thresholds()["browser"]
        deadline = time.monotonic() + caps["max_seconds"]
        navigation_failure: str | None = None
        redirect_to: str | None = None
        navigation_url = url

        def route(r: Route) -> None:
            nonlocal navigation_failure, redirect_to
            is_main = False
            response = None
            try:
                request = r.request
                target = request.url
                host = urlparse(target).hostname or ""
                navigation = request.is_navigation_request()
                is_main = navigation and request.frame.parent_frame is None
                allowed = host in allowed_hosts and request.method in ("GET", "HEAD") and time.monotonic() < deadline
                decision = (
                    guard(target, allowed_hosts) if allowed and navigation and target != navigation_url else allowed
                )
                if decision is not True or not is_public_url(target):
                    if is_main:
                        navigation_failure = (
                            decision if isinstance(decision, str) else "Navigation blocked by capture policy"
                        )
                    r.abort()
                    return

                # Stop redirect responses here and check the next address before navigation.
                timeout = max(1, min(15_000, int((deadline - time.monotonic()) * 1000)))
                response = r.fetch(max_redirects=0, timeout=timeout)
                location = response.headers.get("location", "")
                if 300 <= response.status < 400 and location:
                    if is_main:
                        redirect_to = urljoin(target, location)
                    r.abort()
                    return
                r.fulfill(response=response)
            except (Error, CancelledError) as exc:
                closed = isinstance(exc, CancelledError) or type(exc).__name__ == "TargetClosedError"
                if is_main and not navigation_failure and not redirect_to:
                    navigation_failure = (
                        "Browser closed during page request" if closed else f"Page request failed ({classify(exc)[0]})"
                    )
                if not closed:
                    with suppress(Error, CancelledError):
                        r.abort()
            finally:
                if response is not None:
                    with suppress(Error, CancelledError):
                        response.dispose()

        text = ""
        final_url = url
        title = ""
        try:
            with sync_playwright() as p:
                try:
                    browser = p.chromium.launch(executable_path=os.environ.get("BROWSER_PATH") or None)
                except Error as exc:
                    log.warning("browser_launch_failed", error=type(exc).__name__, fallback="http")
                    return HttpBrowser().capture(url, allowed_hosts)
                page = browser.new_page(
                    viewport={"width": 1280, "height": 800}, user_agent=USER_AGENT, service_workers="block"
                )
                page.route("**/*", route)
                for _ in range(5):
                    redirect_to = None
                    remaining = max(1, min(30_000, int((deadline - time.monotonic()) * 1000)))
                    try:
                        response = page.goto(navigation_url, timeout=remaining, wait_until="domcontentloaded")
                    except Error:
                        if not redirect_to:
                            raise
                        decision = guard(redirect_to, allowed_hosts)
                        if decision is not True:
                            return _blocked(decision)
                        navigation_url = redirect_to
                        continue
                    break
                else:
                    return _blocked("Page exceeded the redirect limit")
                if navigation_failure:
                    return _blocked(navigation_failure)
                if response is None:
                    return _blocked("Navigation did not return a page response")
                if response.status != 200:
                    return _blocked(_http_failure(response.status))
                state = _wait_for_render(page, deadline, caps["max_steps"])
                if state.get("interstitial"):
                    return _blocked("Website presented an access or verification screen")
                text = clean_untrusted(state["text"])
                title = clean_untrusted(state.get("title", ""))[:150]
                final_url = page.url
                if navigation_failure or urlparse(final_url).hostname not in allowed_hosts:
                    return _blocked(navigation_failure or "Navigation to an unapproved host")
                if not state["ready"]:
                    return self._incomplete(text, final_url, title)
                palette = page.evaluate(_CSS_COLORS)
                shot = page.screenshot(type="jpeg", quality=60, timeout=3_000)
                captured = page.evaluate(_RENDER_STATE)
                if not captured["ready"] or captured["signature"] != state["signature"] or page.url != final_url:
                    return self._incomplete(text, final_url, title)
        except (Error, CancelledError) as exc:
            log.warning("capture_failed", error=type(exc).__name__)
            if text and not navigation_failure:
                return self._incomplete(text, final_url, title)
            return _blocked(navigation_failure or f"Browser navigation or rendering failed ({classify(exc)[0]})")
        name = f"{uuid.uuid4().hex}.jpg"
        try:
            (self.out / name).write_bytes(shot)
        except OSError:
            return self._incomplete(text, final_url, title)
        return {
            "access": "ok", "reachable": True, "text": text, "palette": palette, "final_url": final_url,
            "capture_status": "rendered", "palette_source": "computed_css", "screenshot": name, "page_title": title,
            "_image": "data:image/jpeg;base64," + base64.b64encode(shot).decode(),
        }  # fmt: skip

    @staticmethod
    def _incomplete(text: str, url: str, title: str) -> dict[str, Any]:
        return {
            "access": "ok" if text else "blocked",
            "reachable": True,
            "text": text,
            "palette": [],
            "capture_status": "incomplete",
            "page_title": title,
            "capture_error": "A usable screenshot could not be captured",
            "final_url": url,
        }


def search_provider(mode: str) -> SearchProvider:
    key = get_settings().tavily_api_key
    if mode == "mock":
        return MockSearch()
    if not key:
        raise RuntimeError("Add TAVILY_API_KEY to .env, or turn research off for this run.")
    return TavilySearch(key)


def browser_provider(mode: str, out: Path) -> BrowserProvider:
    if mode == "mock":
        return MockBrowser()
    return PlaywrightBrowser(out) if get_settings().browser_enabled else HttpBrowser()
