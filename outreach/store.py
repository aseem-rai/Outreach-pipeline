"""Run-folder persistence and resume support.

Every stage writes its output as JSON under ``runs/<domain>/<timestamp>/`` so a
run is fully inspectable between stages and can resume after a crash, a rate
limit, or a deliberate stop — without re-spending API credits on completed
stages.

Layout::

    runs/acme.com/20260607-164500/
        run_state.json     # which stages are done + metadata
        01_companies.json
        02_contacts.json
        03_sent.json
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

STAGE_FILES = {
    "companies": "01_companies.json",
    "contacts": "02_contacts.json",
    "sent": "03_sent.json",
}
STATE_FILE = "run_state.json"


def _slug(domain: str) -> str:
    return re.sub(r"[^a-zA-Z0-9.-]", "_", domain.strip().lower()) or "run"


class RunStore:
    """Reads/writes one run's artifacts in a single directory."""

    def __init__(self, run_dir: str):
        self.run_dir = run_dir
        os.makedirs(run_dir, exist_ok=True)

    # --- factory helpers ---------------------------------------------------
    @classmethod
    def create(cls, out_dir: str, domain: str, timestamp: str) -> "RunStore":
        run_dir = os.path.join(out_dir, _slug(domain), timestamp)
        return cls(run_dir)

    @classmethod
    def open(cls, run_dir: str) -> "RunStore":
        if not os.path.isdir(run_dir):
            raise FileNotFoundError(f"run directory not found: {run_dir}")
        return cls(run_dir)

    # --- generic IO --------------------------------------------------------
    def _path(self, filename: str) -> str:
        return os.path.join(self.run_dir, filename)

    def write_stage(self, stage: str, records: list[dict[str, Any]]) -> None:
        path = self._path(STAGE_FILES[stage])
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(records, fh, indent=2, ensure_ascii=False)
        self._mark_done(stage, len(records))

    def read_stage(self, stage: str) -> list[dict[str, Any]] | None:
        path = self._path(STAGE_FILES[stage])
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def has_stage(self, stage: str) -> bool:
        return os.path.exists(self._path(STAGE_FILES[stage]))

    # --- run state ---------------------------------------------------------
    def read_state(self) -> dict[str, Any]:
        path = self._path(STATE_FILE)
        if not os.path.exists(path):
            return {"stages": {}}
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def write_state(self, state: dict[str, Any]) -> None:
        with open(self._path(STATE_FILE), "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2, ensure_ascii=False)

    def _mark_done(self, stage: str, count: int) -> None:
        state = self.read_state()
        state.setdefault("stages", {})[stage] = {"done": True, "count": count}
        self.write_state(state)

    def init_meta(self, **meta: Any) -> None:
        state = self.read_state()
        state.update(meta)
        self.write_state(state)
