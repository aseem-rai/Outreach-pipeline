"""Stage 1 — Ocean.io: seed domain -> lookalike company domains.

Ocean.io's API reference is gated behind a logged-in account, so the real call
is written defensively: the endpoint and the response field paths are both
overridable by env vars, and the parser scans the JSON for anything that looks
like a company domain. Run ``python -m outreach.probe`` once with your real key
to capture the exact response shape, then tighten the parser if needed.

Auth: bearer token from Ocean.io Settings -> API tokens. Credits are consumed
per result returned.
"""

from __future__ import annotations

import logging
import os
import re

import requests

from ..backends.mock_data import mock_lookalikes
from ..config import Settings
from ..http import request_json
from ..models import Company

log = logging.getLogger("outreach.ocean")

_DOMAIN_RE = re.compile(r"^(?:[a-z0-9-]+\.)+[a-z]{2,}$", re.IGNORECASE)


def _clean(raw: str) -> str:
    """Normalize a domain: strip scheme, path, and a leading www."""
    d = (raw or "").strip().lower()
    d = d.split("://", 1)[-1].split("/", 1)[0]
    return d[4:] if d.startswith("www.") else d

# Overridable so we can correct it after a live probe without touching code.
OCEAN_SIMILAR_URL = os.getenv(
    "OCEAN_SIMILAR_URL", "https://api.ocean.io/v3/search/companies"
)

MAX_PAGES = 20  # safety cap on pagination loops


class OceanError(RuntimeError):
    pass


class OceanClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.real = settings.use_real_ocean()

    def get_lookalikes(self, seed_domain: str, limit: int) -> list[Company]:
        """Return up to ``limit`` de-duplicated lookalike companies (seed excluded)."""
        if not self.real:
            return mock_lookalikes(seed_domain, limit)[:limit]
        return self._real_lookalikes(seed_domain, limit)

    # --- real backend ------------------------------------------------------
    def _real_lookalikes(self, seed_domain: str, limit: int) -> list[Company]:
        """Fetch up to ``limit`` lookalikes, following the ``searchAfter`` cursor.

        Ocean returns ~50 per page plus a ``searchAfter`` cursor; we send that
        cursor back in the next request's body to page through results until we
        have enough (or the results run out).
        """
        headers = {
            "x-api-token": self.settings.ocean_api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        page_size = min(max(limit, 1), 50)
        seen: set[str] = {_clean(seed_domain)}
        out: list[Company] = []
        cursor: str | None = None

        log.info("Ocean.io similar-companies: %s (limit=%d)", seed_domain, limit)
        for page in range(1, MAX_PAGES + 1):
            body: dict[str, object] = {
                "companiesFilters": {"lookalikeDomains": [seed_domain]},
                "size": page_size,
            }
            if cursor:
                body["searchAfter"] = cursor

            data = request_json("POST", OCEAN_SIMILAR_URL, headers=headers, json=body)
            rows = data.get("companies", []) if isinstance(data, dict) else []
            out.extend(self._parse_page(rows, seen))
            cursor = data.get("searchAfter") if isinstance(data, dict) else None
            log.debug("Ocean.io page %d: %d rows, %d/%d kept", page, len(rows), len(out), limit)

            if len(out) >= limit or not rows or not cursor:
                break

        if not out:
            log.warning(
                "Ocean.io returned no parseable domains. Inspect the raw response "
                "with `python -m outreach.probe ocean %s` and adjust the parser/URL.",
                seed_domain,
            )
        return out[:limit]

    @staticmethod
    def _parse_page(rows: list, seen: set[str]) -> list[Company]:
        """Parse one page of companies, de-duplicating against ``seen``.

        Confirmed shape: ``{"companies": [{"company": {"domain": ..., "name":
        ...}}], "searchAfter": <cursor>}``. We read the company domain directly
        (a blind recursive walk wrongly picks up nested LinkedIn/social URLs as
        "companies").
        """
        out: list[Company] = []
        for row in rows:
            company = row.get("company", row) if isinstance(row, dict) else {}
            domain = _clean(str(company.get("domain") or company.get("website") or ""))
            if not domain or domain in seen or not _DOMAIN_RE.match(domain):
                continue
            seen.add(domain)
            out.append(Company(
                domain=domain,
                name=str(company.get("name") or ""),
                similarity=company.get("score") or company.get("similarity"),
            ))
        return out
