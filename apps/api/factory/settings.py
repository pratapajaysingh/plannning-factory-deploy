"""Environment settings and YAML config."""

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
API_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = REPO_ROOT / "config"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore", env_ignore_empty=True)

    judge_mode: bool = False
    staging_admission: bool = False
    mock_only: bool = False
    efficient_planning: bool = True
    direct_single_gap: bool = False
    llm_mode: Literal["mock", "live"] = "mock"
    model_cheap: str = ""
    model_mid: str = ""
    model_strong: str = ""
    model_vision: str = ""
    research_enabled: bool = True
    browser_enabled: bool = False
    tavily_api_key: str = ""
    database_url: str = "sqlite:///./data/factory.db"
    artifact_dir: str = "./data/artifacts"
    web_origin: str = "http://localhost:3000"
    max_retries: int = 2
    mock_station_delay_ms: int = 1100

    def model_for(self, tier: str) -> str:
        return str(getattr(self, f"model_{tier}", ""))

    @property
    def db_url(self) -> str:
        """SQLite paths are relative to the repo root, whatever folder the server starts in."""
        prefix = "sqlite:///./"
        if self.database_url.startswith(prefix):
            path = REPO_ROOT / self.database_url[len(prefix) :]
            path.parent.mkdir(parents=True, exist_ok=True)
            return f"sqlite:///{path.as_posix()}"
        return self.database_url

    @property
    def artifacts(self) -> Path:
        path = Path(self.artifact_dir)
        path = path if path.is_absolute() else REPO_ROOT / path
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()


class Room(BaseModel):
    name: str
    color: str
    phase: int


class Station(BaseModel):
    id: int
    name: str
    game_name: str
    room: str
    kind: str
    tier: str
    description: str
    inputs: list[str]
    outputs: list[str]
    prompt: str | None = None
    substeps: list[dict[str, str]] = []


class Registry(BaseModel):
    rooms: dict[str, Room]
    stations: list[Station]

    def station(self, sid: int) -> Station:
        return next(s for s in self.stations if s.id == sid)


def _load(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


@lru_cache
def get_registry() -> Registry:
    return Registry.model_validate(_load(CONFIG_DIR / "agents.yaml"))


@lru_cache
def get_thresholds() -> dict[str, Any]:
    return _load(CONFIG_DIR / "thresholds.yaml")


@lru_cache
def get_checklist(project_type: str) -> list[dict[str, Any]]:
    path = CONFIG_DIR / "checklists" / f"{project_type}.yaml"
    if not path.exists():
        path = CONFIG_DIR / "checklists" / "generic.yaml"
    areas = list(_load(path)["areas"])
    assert isinstance(areas, list)
    seen = {a["id"] for a in areas}
    core_path = CONFIG_DIR / "checklists" / "core_loop.yaml"
    if core_path.exists():
        for area in _load(core_path)["areas"]:
            if area["id"] not in seen:
                areas.append(area)
                seen.add(area["id"])
    return areas
