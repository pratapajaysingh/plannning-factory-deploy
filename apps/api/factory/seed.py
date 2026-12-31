"""Create the demo project with the sample request."""

import uuid

from .db import Project, session
from .migrate import upgrade

SAMPLE = "We need an app like Uber for dog groomers. Launch soon. Not too expensive."


def seed() -> str:
    upgrade()
    pid = uuid.uuid4().hex[:12]
    with session() as s:
        s.add(
            Project(
                id=pid, title="Dog groomer app", client_name="Sample client",
                source={"documents": [{"id": "request", "name": "Request", "text": SAMPLE}]},
                client_token=uuid.uuid4().hex + uuid.uuid4().hex[:8],
            )
        )  # fmt: skip
    return pid


if __name__ == "__main__":
    print(f"Created the demo project. Open http://localhost:3000/projects/{seed()}")
