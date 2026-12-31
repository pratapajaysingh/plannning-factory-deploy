"""Bring the database to the latest schema."""

from alembic import command
from alembic.config import Config

from .settings import API_ROOT, get_settings


def upgrade() -> None:
    cfg = Config()
    cfg.set_main_option("script_location", (API_ROOT / "migrations").as_posix())
    cfg.set_main_option("sqlalchemy.url", get_settings().db_url.replace("%", "%%"))
    command.upgrade(cfg, "head")


if __name__ == "__main__":
    upgrade()
