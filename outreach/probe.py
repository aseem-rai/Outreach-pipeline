"""Inspect raw API responses to confirm exact field shapes.

Ocean.io's API reference is gated, and Prospeo's per-field naming can vary, so
this prints the raw JSON a real call returns. Use it once after dropping your
keys in ``.env`` to verify (and, if needed, correct) the parsers in the stage
modules.

Usage::

    python -m outreach.probe prospeo stripe.com
    python -m outreach.probe ocean stripe.com
"""

from __future__ import annotations

import json
import sys

from .config import Settings
from .http import HttpError, request_json
from .stages.ocean import OCEAN_SIMILAR_URL
from .stages.prospeo import ENRICH_PERSON_URL, SEARCH_PERSON_URL


def _dump(label: str, data: object) -> None:
    print(f"\n===== {label} =====")
    print(json.dumps(data, indent=2, ensure_ascii=False)[:6000])


def probe_prospeo(settings: Settings, domain: str) -> None:
    if not settings.prospeo_api_key:
        sys.exit("Set PROSPEO_API_KEY in .env first.")
    headers = {"X-KEY": settings.prospeo_api_key, "Content-Type": "application/json"}
    search = request_json("POST", SEARCH_PERSON_URL, headers=headers, json={
        "page": 1,
        "filters": {
            "company": {"websites": {"include": [domain]}},
            "person_seniority": {"include": ["Founder/Owner", "C-Suite", "Vice President"]},
        },
    })
    _dump(f"Prospeo search-person :: {domain}", search)

    results = search.get("results", []) if isinstance(search, dict) else []
    if results:
        pid = results[0].get("person", {}).get("person_id")
        enrich = request_json("POST", ENRICH_PERSON_URL, headers=headers,
                              json={"data": {"person_id": pid}})
        _dump(f"Prospeo enrich-person :: {pid}", enrich)


def probe_ocean(settings: Settings, domain: str) -> None:
    if not settings.ocean_api_key:
        sys.exit("Set OCEAN_API_KEY in .env first.")
    headers = {
        "x-api-token": settings.ocean_api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    print(f"POST {OCEAN_SIMILAR_URL}")
    data = request_json("POST", OCEAN_SIMILAR_URL, headers=headers,
                        json={"lookalikeDomains": [domain], "size": 10})
    _dump(f"Ocean.io similar :: {domain}", data)


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) < 2 or argv[0] not in {"prospeo", "ocean"}:
        print("usage: python -m outreach.probe {prospeo|ocean} <domain>", file=sys.stderr)
        return 2

    settings = Settings.from_env()
    tool, domain = argv[0], argv[1]
    try:
        (probe_prospeo if tool == "prospeo" else probe_ocean)(settings, domain)
    except HttpError as exc:
        print(f"\nHTTP error {exc.status}: {exc.body}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
