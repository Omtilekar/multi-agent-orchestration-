"""Made-up GitHub news, read from a JSON file. Used by tests and by `harness --fake --github`."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from harness.schemas import GitHubUpdate


class FakeGitHub:
    """In the file, a time is a number of hours before now, so the news always looks fresh."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def read_updates(self, since: datetime, until: datetime) -> GitHubUpdate:
        def dated(values: dict[str, Any]) -> dict[str, Any]:
            return {
                key: until - timedelta(hours=value) if key.endswith("_at") else value
                for key, value in values.items()
            }

        content = json.loads(self._path.read_bytes(), object_hook=dated)
        return GitHubUpdate.model_validate({**content, "since": since, "until": until})
