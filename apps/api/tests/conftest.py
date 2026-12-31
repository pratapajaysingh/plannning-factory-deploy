import os
import tempfile
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from factory.settings import Settings

_tmp = Path(tempfile.mkdtemp(prefix="factory-test-"))
# The live .env can supply credentials even when a test sets an empty variable.
Settings.model_config["env_file"] = None
os.environ.update(
    DATABASE_URL=f"sqlite:///{(_tmp / 'test.db').as_posix()}",
    ARTIFACT_DIR=str(_tmp / "artifacts"),
    LLM_MODE="mock",
    MOCK_STATION_DELAY_MS="0",
    RESEARCH_ENABLED="true",
    TAVILY_API_KEY="",
)

from fastapi.testclient import TestClient  # noqa: E402

from factory.api import create_app  # noqa: E402

SAMPLE = "We need an app like Uber for dog groomers. Launch soon. Not too expensive."


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mock mode must never open an outside connection."""
    import socket

    real = socket.socket.connect

    def guarded(self: socket.socket, address: Any) -> Any:
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"Network call to {address}")
        return real(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)


@pytest.fixture(scope="session")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as c:
        yield c


class Driver:
    """Plays the PM and the client against the real API."""

    def __init__(self, client: TestClient, text: str = SAMPLE, title: str = "Groomer app", **options: Any) -> None:
        self.c = client
        self.project = client.post(
            "/api/projects", json={"title": title, "client_name": "Paws Ltd", "raw_text": text}
        ).json()
        self.pid = self.project["id"]
        res = client.post(f"/api/projects/{self.pid}/runs", json=options)
        assert res.status_code == 201, res.text
        self.rid = res.json()["id"]
        self.questions: list[dict[str, Any]] = []

    def wait(self) -> str:
        """Wait until the run needs someone. Returns the gate name, 'completed' or 'failed'."""
        end = time.monotonic() + 20
        while time.monotonic() < end:
            run = self.c.get(f"/api/runs/{self.rid}").json()
            if run["status"] == "waiting" and (g := self.gates()):
                return str(g[0]["gate"])
            if run["status"] in ("completed", "failed"):
                return str(run["status"])
            time.sleep(0.01)
        raise AssertionError(f"timed out: {run}")

    def gates(self) -> list[dict[str, Any]]:
        return self.c.get(f"/api/runs/{self.rid}/gates").json()

    def payload(self) -> dict[str, Any]:
        return self.gates()[0]["payload"]

    @property
    def state(self) -> dict[str, Any]:
        return self.c.get(f"/api/runs/{self.rid}/state").json()

    @property
    def events(self) -> list[dict[str, Any]]:
        return self.c.get(f"/api/runs/{self.rid}/log").json()

    def grill(self, pick: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
        q = self.payload()["question"]
        self.questions.append(q)
        res = self.c.post(f"/api/runs/{self.rid}/grill/answer", json={"qid": q["qid"], **pick(q)})
        assert res.status_code == 202, res.text

    def gate(self, name: str, **body: Any) -> Any:
        return self.c.post(f"/api/runs/{self.rid}/gates/{name}", json=body)

    def answer_client(self, answer: str | None = None, **extra: Any) -> Any:
        packet = self.c.get(f"/api/client/{self.project['client_token']}").json()
        answers = [
            {"question_id": q["id"], "answer": answer if answer is not None else (q["options"] or ["We agree"])[0]}
            for q in packet["questions"]
        ]
        decisions = [
            {"idea_id": i["id"], "decision": "accept" if n == 0 else "defer"} for n, i in enumerate(packet["ideas"])
        ]
        return self.c.post(
            f"/api/client/{self.project['client_token']}/answers",
            json={"round": packet["round"], "answers": answers, "idea_decisions": decisions, **extra},
        )

    def step(self, gate: str) -> None:
        """The happy-path answer for each gate."""
        if gate == "grill":
            self.grill(default_pm)
        elif gate == "gate1":
            assert self.gate("gate1", action="approve", competitors=self.payload()["candidates"]).status_code == 202
        elif gate == "originality":
            assert self.gate("originality", action="drop").status_code == 202
        elif gate == "gate2":
            res = self.gate("gate2", action="approve")
            assert res.status_code == 202, res.text
        elif gate == "client":
            assert self.answer_client().status_code == 202
        elif gate == "gate3":
            res = self.gate("gate3", action="client_approved", approver="Dana")
            assert res.status_code == 202, res.text
        elif gate == "gate4":
            assert self.gate("gate4", action="approve").status_code == 202

    def until(self, stop: str) -> None:
        for _ in range(60):
            gate = self.wait()
            if gate == stop:
                return
            assert gate not in ("completed", "failed"), f"reached {gate} before {stop}"
            self.step(gate)
        raise AssertionError(f"never reached {stop}")


def default_pm(q: dict[str, Any]) -> dict[str, Any]:
    if "client" in q["recommended"]:
        return {"action": "ask_client"}
    return {"action": "answer", "answer": q["recommended"], "has_authority": True}


@pytest.fixture
def drive(client: TestClient) -> Callable[..., Driver]:
    return lambda **kw: Driver(client, **kw)
