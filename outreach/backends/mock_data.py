"""Deterministic mock data generators.

Output is seeded from the input (domain / name) via SHA-256, so a given seed
always produces the same lookalikes, people, and emails. That makes demos and
tests reproducible, and lets the full pipeline run end to end with zero keys.
"""

from __future__ import annotations

import hashlib

from ..models import Company, Contact

_SUFFIXES = ["io", "ai", "com", "co", "app", "tech", "cloud", "hq"]
_STEMS = [
    "northstar", "brightwave", "lumen", "vertex", "quanta", "harbor", "ember",
    "cobalt", "summit", "orbit", "delta", "nimbus", "atlas", "pioneer", "ironclad",
    "meridian", "cascade", "beacon", "tessera", "halcyon",
]
_FIRST = ["Alex", "Jordan", "Priya", "Marcus", "Sofia", "Liam", "Nina", "Omar",
          "Grace", "Diego", "Mei", "Noah", "Aisha", "Ethan", "Yuki"]
_LAST = ["Carter", "Nguyen", "Patel", "Rossi", "Khan", "Silva", "Johnson",
         "Okafor", "Lindqvist", "Tanaka", "Mendoza", "Cohen", "Park", "Adebayo"]
_TITLES = [
    ("Chief Executive Officer", "c_suite"),
    ("Chief Technology Officer", "c_suite"),
    ("Chief Marketing Officer", "c_suite"),
    ("VP of Sales", "vp"),
    ("VP of Engineering", "vp"),
    ("Founder", "founder"),
    ("Head of Growth", "head"),
]


def _rng_ints(seed: str, n: int) -> list[int]:
    """A small deterministic stream of ints derived from ``seed``."""
    out: list[int] = []
    counter = 0
    while len(out) < n:
        h = hashlib.sha256(f"{seed}:{counter}".encode()).digest()
        out.extend(h)
        counter += 1
    return out[:n]


def mock_lookalikes(seed_domain: str, limit: int) -> list[Company]:
    ints = _rng_ints(seed_domain, max(limit, 1) * 3)
    companies: list[Company] = []
    seen: set[str] = {seed_domain.lower()}
    i = 0
    while len(companies) < limit and i + 2 < len(ints):
        stem = _STEMS[ints[i] % len(_STEMS)]
        suffix = _SUFFIXES[ints[i + 1] % len(_SUFFIXES)]
        domain = f"{stem}{(ints[i + 2] % 90) + 10}.{suffix}"
        i += 3
        if domain in seen:
            continue
        seen.add(domain)
        similarity = round(0.95 - 0.03 * len(companies), 3)
        companies.append(
            Company(domain=domain, name=stem.capitalize(), similarity=similarity)
        )
    return companies


def mock_contacts(company: Company, limit: int) -> list[Contact]:
    ints = _rng_ints(company.domain, max(limit, 1) * 4)
    contacts: list[Contact] = []
    for k in range(min(limit, len(_TITLES))):
        base = k * 4
        first = _FIRST[ints[base] % len(_FIRST)]
        last = _LAST[ints[base + 1] % len(_LAST)]
        title, seniority = _TITLES[(ints[base + 2] + k) % len(_TITLES)]
        # Mostly valid emails, with the occasional risky/invalid to exercise
        # the deliverability gate downstream.
        status = ["valid", "valid", "valid", "risky", "invalid"][ints[base + 3] % 5]
        local = f"{first}.{last}".lower()
        contacts.append(
            Contact(
                full_name=f"{first} {last}",
                first_name=first,
                last_name=last,
                job_title=title,
                seniority=seniority,
                linkedin_url=f"https://www.linkedin.com/in/{local}-{ints[base] % 1000}",
                email=f"{local}@{company.domain}",
                email_status=status,
                company_domain=company.domain,
                company_name=company.name,
                source="prospeo-mock",
            )
        )
    return contacts
