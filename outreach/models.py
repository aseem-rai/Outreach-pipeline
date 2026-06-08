"""Plain data carriers passed between pipeline stages.

Each stage's output is the next stage's input, and every object round-trips
to/from JSON so runs can be persisted and resumed (see ``outreach.store``).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Company:
    """A lookalike company produced by stage 1 (Ocean.io)."""

    domain: str
    name: str = ""
    similarity: float | None = None
    source: str = "ocean"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Company":
        return cls(
            domain=d["domain"],
            name=d.get("name", ""),
            similarity=d.get("similarity"),
            source=d.get("source", "ocean"),
        )


@dataclass
class Contact:
    """A decision-maker produced by stage 2 (Prospeo).

    Prospeo returns the LinkedIn URL and the verified work email together, so
    this single object carries everything stage 3 needs to send.
    """

    full_name: str = ""
    first_name: str = ""
    last_name: str = ""
    job_title: str = ""
    seniority: str = ""
    linkedin_url: str = ""
    email: str = ""
    # valid | risky | invalid | unknown — drives the deliverability gate.
    email_status: str = "unknown"
    company_domain: str = ""
    company_name: str = ""
    source: str = "prospeo"

    def display_name(self) -> str:
        return self.full_name or " ".join(p for p in (self.first_name, self.last_name) if p) or self.email

    def dedup_key(self) -> str:
        """Identity for de-duplication: prefer email, fall back to LinkedIn."""
        return (self.email or self.linkedin_url).strip().lower()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Contact":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in d.items() if k in known})


@dataclass
class SendResult:
    """Outcome of a single stage-3 send."""

    email: str
    # sent | sandbox | skipped | error
    status: str
    subject: str = ""
    message_id: str = ""
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SendResult":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in d.items() if k in known})
