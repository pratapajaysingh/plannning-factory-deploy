"""One task runner for Windows, macOS and Linux. `make <task>` calls this file.

If uv is missing or unusable it is installed into .tools, inside this folder only.
"""

import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API, WEB, TOOLS = ROOT / "apps/api", ROOT / "apps/web", ROOT / ".tools"
WIN = os.name == "nt"
BIN = "Scripts" if WIN else "bin"
PNPM = [os.environ["PNPM_BIN"]] if os.environ.get("PNPM_BIN") else ["npx", "-y", "pnpm@10.34.10"]


def load_env() -> dict[str, str]:
    """Real environment variables win over .env."""
    env = {}
    path = ROOT / ".env"
    for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
        key, sep, value = line.partition("=")
        value = value.split(" #")[0].strip()
        if sep and not key.strip().startswith("#") and value:
            env[key.strip()] = value
    return {**env, **os.environ}


def resolve(cmd: list[str]) -> list[str]:
    return [shutil.which(cmd[0]) or cmd[0], *cmd[1:]]


def run(*cmd: str, cwd: Path = ROOT, env: dict[str, str] | None = None) -> None:
    print("> " + " ".join(cmd), flush=True)
    code = subprocess.run(resolve(list(cmd)), cwd=cwd, env=env or load_env()).returncode
    if code:
        sys.exit(code)


def together(jobs: list[tuple[list[str], Path]]) -> None:
    """Run independent checks at the same time and report every failure."""
    procs = [(c, subprocess.Popen(resolve(c), cwd=d, env=load_env())) for c, d in jobs]
    failed = [" ".join(c) for c, p in procs if p.wait()]
    if failed:
        sys.exit("Failed: " + "; ".join(failed))


def usable_uv(path: str) -> bool:
    try:
        probe = subprocess.run([path, "--version"], capture_output=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0 and probe.stdout.startswith(b"uv ")


def uv() -> str:
    found = shutil.which("uv")
    if found and usable_uv(found):
        return found
    if found:
        print(f"Cannot run {found}. Trying project-local uv.", flush=True)
    exe = TOOLS / BIN / ("uv.exe" if WIN else "uv")
    if usable_uv(str(exe)):
        return str(exe)
    print("Installing uv into .tools", flush=True)
    venv.create(TOOLS, with_pip=True)
    run(str(TOOLS / BIN / "python"), "-m", "pip", "install", "-q", "--force-reinstall", "uv")
    if not usable_uv(str(exe)):
        sys.exit(f"Installed uv failed its version check at {exe}")
    return str(exe)


def py(*args: str) -> list[str]:
    return [str(API / ".venv" / BIN / "python"), *args]


def free_port(wanted: int) -> int:
    for port in range(wanted, wanted + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    sys.exit(f"No free port near {wanted}")


def setup() -> None:
    enabled = load_env().get("BROWSER_ENABLED", "").strip("'\"").lower() in {"1", "true", "yes", "on", "t", "y"}
    extras = ["--extra", "browser"] if enabled else []
    run(uv(), "sync", "--extra", "live", *extras, cwd=API)
    run(*PNPM, "install")
    run(*py("-m", "factory.migrate"), cwd=API)
    print("\nReady. Start the app with: make dev")


def warm(base: str) -> None:
    """Ask for each page once, so the first click in a demo does not wait for the compiler."""
    for path in ("/", "/projects/warm-up", "/client/warm-up"):
        for _ in range(30):
            try:
                urllib.request.urlopen(base + path, timeout=60).close()
                break
            except urllib.error.HTTPError:
                break
            except OSError:
                time.sleep(1)


def dev() -> None:
    env = load_env()
    api, web = (free_port(int(env.get("API_PORT", "8000"))), free_port(int(env.get("WEB_PORT", "3000"))))
    env.update(
        NEXT_PUBLIC_API_BASE_URL=f"http://localhost:{api}", WEB_ORIGIN=f"http://localhost:{web},http://127.0.0.1:{web}"
    )
    print(f"\n  App: http://localhost:{web}\n  API: http://localhost:{api}/docs\n", flush=True)
    procs = [
        subprocess.Popen(py("-m", "uvicorn", "factory.api:app", "--port", str(api)), cwd=API, env=env),
        subprocess.Popen(
            resolve(["node", str(ROOT / "node_modules/next/dist/bin/next"), "dev", "-H", "localhost", "-p", str(web)]),
            cwd=WEB,
            env=env,
        ),
    ]
    threading.Thread(target=warm, args=(f"http://localhost:{web}",), daemon=True).start()
    keep_running(procs)


def keep_running(procs: list[subprocess.Popen[bytes]]) -> None:
    """Wait until one program stops, then stop the others."""
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()


def share() -> None:
    """Put a sample-only copy online at a temporary address. Your own projects and keys are not in it."""
    exe = TOOLS / "cloudflared" / ("cloudflared.exe" if WIN else "cloudflared")
    tunnel = str(exe) if exe.exists() else shutil.which("cloudflared")
    if not tunnel:
        sys.exit(f"Download cloudflared from https://github.com/cloudflare/cloudflared/releases and save it as {exe}")
    api, web = free_port(8201), free_port(3201)
    data = f"./data/share/{int(time.time())}"
    env = {
        **os.environ,
        "LLM_MODE": "mock",
        "MOCK_ONLY": "true",
        "JUDGE_MODE": "false",
        "RESEARCH_ENABLED": "true",
        "BROWSER_ENABLED": "false",
        "DATABASE_URL": f"sqlite:///{data}/factory.db",
        "ARTIFACT_DIR": f"{data}/artifacts",
        "WEB_ORIGIN": f"http://127.0.0.1:{web}",
        "NEXT_DIST_DIR": ".next-share",
        "NEXT_PUBLIC_API_BASE_URL": "",
        "NEXT_PUBLIC_LIVE": "poll",
        "API_PROXY": f"http://127.0.0.1:{api}",
    }
    node = ["node", str(ROOT / "node_modules/next/dist/bin/next")]
    run(*node, "build", cwd=WEB, env=env)
    jobs = [
        (py("-m", "uvicorn", "factory.api:app", "--host", "127.0.0.1", "--port", str(api)), API),
        ([*node, "start", "-H", "127.0.0.1", "-p", str(web)], WEB),
        ([tunnel, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{web}"], ROOT),
    ]
    print("\nThe public link ends in trycloudflare.com. It works until you stop this command.\n", flush=True)
    keep_running([subprocess.Popen(resolve(c), cwd=d, env=env) for c, d in jobs])


def test() -> None:
    together([(py("-m", "pytest", "-q", "-n", "3"), API), ([*PNPM, "test"], WEB)])


def lint() -> None:
    together(
        [
            (py("-m", "ruff", "check", "."), API),
            (py("-m", "ruff", "format", "--check", "."), API),
            (py("-m", "mypy"), API),
            ([*PNPM, "lint"], WEB),
            ([*PNPM, "typecheck"], WEB),
        ]
    )


def e2e() -> None:
    run(*PNPM, "e2e", cwd=WEB)


def seed() -> None:
    run(*py("-m", "factory.seed"), cwd=API)


def fake() -> None:
    """Walk all 24 stations with fake events (map development)."""
    run(*py("-m", "factory.fake_emitter"), cwd=API)


def browser() -> None:
    run(uv(), "sync", "--extra", "live", "--extra", "browser", cwd=API)
    if not load_env().get("BROWSER_PATH"):
        run(*py("-m", "playwright", "install", "chromium"), cwd=API)


TASKS = {f.__name__: f for f in (setup, dev, share, test, lint, e2e, seed, fake, browser)}

if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    if name not in TASKS:
        sys.exit("Usage: make " + " | ".join(TASKS))
    TASKS[name]()
