"""Stage 2 — Prospeo: company domain -> decision-makers + LinkedIn + email.

Prospeo's old ``domain-search`` endpoint was removed; the current API is a
two-step flow, both confirmed against the live API:

  1. ``POST /search-person`` — find people at a domain, filtered by seniority.
     Returns name, ``current_job_title``, ``linkedin_url`` and a ``person_id``
     (but no email). 1 credit per search that returns results.
  2. ``POST /enrich-person`` — resolve one person (by ``person_id``) to a
     verified work ``email``. 1 credit per verified email; free if re-enriched
     within 90 days.

So one company costs 1 (search) + up to ``limit`` (enrich) credits. We cap
enrichment at ``limit`` people to keep spend bounded.

Auth header: ``X-KEY``.
"""

from __future__ import annotations

import logging

from ..backends.mock_data import mock_contacts
from ..config import Settings
from ..http import HttpError, request_json
from ..models import Company, Contact

log = logging.getLogger("outreach.prospeo")

SEARCH_PERSON_URL = "https://api.prospeo.io/search-person"
ENRICH_PERSON_URL = "https://api.prospeo.io/enrich-person"

MAX_PAGES = 10  # safety cap on search-person pagination

# Map our internal seniority tokens -> Prospeo's exact enum strings.
# Prospeo enum: Founder/Owner, C-Suite, Partner, Vice President, Head,
#               Director, Manager, Senior, Entry, Intern.
_SENIORITY_ENUM = {
    "c_suite": "C-Suite", "c-suite": "C-Suite", "csuite": "C-Suite",
    "vp": "Vice President", "vice president": "Vice President",
    "founder": "Founder/Owner", "owner": "Founder/Owner",
    "partner": "Partner", "head": "Head", "director": "Director",
}

# Prospeo email verification status -> our gate vocabulary.
_STATUS_MAP = {
    "VERIFIED": "valid",
    "ACCEPT_ALL": "risky",
    "CATCH_ALL": "risky",
    "UNVERIFIED": "unknown",
    "NOT_FOUND": "invalid",
    "NOT_VALID": "invalid",
    "INVALID": "invalid",
}


class ProspeoError(RuntimeError):
    pass


class ProspeoClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.real = settings.use_real_prospeo()

    def find_decision_makers(
        self, company: Company, seniorities: tuple[str, ...], limit: int
    ) -> list[Contact]:
        """Return up to ``limit`` decision-makers (with emails) for a company."""
        if not self.real:
            contacts = mock_contacts(company, max(limit * 2, limit))
            kept = [c for c in contacts if _mock_is_decision_maker(c, seniorities)]
            return (kept or contacts)[:limit]
        return self._real_find(company, seniorities, limit)

    # --- real backend ------------------------------------------------------
    def _real_find(
        self, company: Company, seniorities: tuple[str, ...], limit: int
    ) -> list[Contact]:
        people = self._search_people(company, seniorities, limit)
        if not people:
            return []

        contacts: list[Contact] = []
        for person in people[:limit]:  # cap enrichment spend at `limit`
            contact = self._person_to_contact(person, company)
            email, status = self._enrich_email(person.get("person_id", ""))
            contact.email = email
            contact.email_status = status
            contacts.append(contact)
        return contacts

    def _headers(self) -> dict[str, str]:
        return {"X-KEY": self.settings.prospeo_api_key, "Content-Type": "application/json"}

    def _search_people(
        self, company: Company, seniorities: tuple[str, ...], limit: int
    ) -> list[dict]:
        """Page through search-person until we have at least ``limit`` people.

        Each page is 25 results and costs 1 credit, so we stop as soon as we
        have enough candidates to enrich — usually page 1.
        """
        enum = _to_prospeo_seniorities(seniorities)
        company_filter: dict[str, object] = {"company": {"websites": {"include": [company.domain]}}}
        use_seniority = bool(enum)

        people: list[dict] = []
        page = 1
        while len(people) < limit and page <= MAX_PAGES:
            filters = dict(company_filter)
            if use_seniority:
                filters["person_seniority"] = {"include": enum}
            body = {"page": page, "filters": filters}

            try:
                data = request_json("POST", SEARCH_PERSON_URL, headers=self._headers(), json=body)
            except HttpError as exc:
                if exc.status == 401:
                    raise ProspeoError("Prospeo auth failed (401) — check PROSPEO_API_KEY") from exc
                # Bad seniority enum etc. — drop the filter and retry this page.
                if exc.status == 400 and use_seniority:
                    log.warning("Prospeo search rejected filters (%s); retrying unfiltered.", exc)
                    use_seniority = False
                    continue
                raise

            if isinstance(data, dict) and data.get("error"):
                raise ProspeoError(f"Prospeo search error: {data.get('error_code') or data}")

            results = data.get("results", []) if isinstance(data, dict) else []
            people.extend(r["person"] for r in results if isinstance(r, dict) and r.get("person"))

            pagination = data.get("pagination", {}) if isinstance(data, dict) else {}
            total_page = pagination.get("total_page", page)
            if not results or page >= total_page:
                break
            page += 1

        return people

    def _enrich_email(self, person_id: str) -> tuple[str, str]:
        if not person_id:
            return "", "unknown"
        try:
            data = request_json("POST", ENRICH_PERSON_URL, headers=self._headers(),
                                json={"data": {"person_id": person_id}})
        except HttpError as exc:
            log.warning("Prospeo enrich failed for %s: %s", person_id, exc)
            return "", "unknown"

        if isinstance(data, dict) and data.get("error"):
            return "", "unknown"

        email_obj = (data.get("person", {}) or {}).get("email") or {}
        if not email_obj.get("revealed") or not email_obj.get("email"):
            return "", "invalid"
        status = _STATUS_MAP.get(str(email_obj.get("status", "")).upper(), "unknown")
        return email_obj.get("email", ""), status

    @staticmethod
    def _person_to_contact(person: dict, company: Company) -> Contact:
        first = person.get("first_name") or ""
        last = person.get("last_name") or ""
        full = person.get("full_name") or " ".join(p for p in (first, last) if p)
        # Seniority lives on the current job in job_history.
        seniority = ""
        for job in person.get("job_history", []) or []:
            if isinstance(job, dict) and job.get("current"):
                seniority = job.get("seniority", "") or ""
                break
        return Contact(
            full_name=full,
            first_name=first,
            last_name=last,
            job_title=person.get("current_job_title") or "",
            seniority=seniority,
            linkedin_url=person.get("linkedin_url") or "",
            company_domain=company.domain,
            company_name=company.name,
            source="prospeo",
        )


def _to_prospeo_seniorities(seniorities: tuple[str, ...]) -> list[str]:
    out: list[str] = []
    for s in seniorities:
        mapped = _SENIORITY_ENUM.get(s.strip().lower())
        if mapped and mapped not in out:
            out.append(mapped)
    return out


def _mock_is_decision_maker(contact: Contact, seniorities: tuple[str, ...]) -> bool:
    sen = (contact.seniority or "").lower()
    return any(s in sen for s in seniorities)
