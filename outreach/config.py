"""Runtime configuration: merges .env, environment, and CLI flags.

The key rule: a stage runs against its **real** API when its key is present and
mock isn't forced; otherwise it falls back to the **mock** backend. This lets
the whole pipeline run end to end whether or not credentials exist yet.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

try:  # python-dotenv is optional at import time; .env is just a convenience.
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover - missing dependency shouldn't crash help
    pass


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


def _truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


DEFAULT_SENIORITIES = ("c_suite", "vp", "founder", "owner", "partner", "head")


@dataclass
class Settings:
    seed_domain: str = ""

    # Credentials
    ocean_api_key: str = ""
    prospeo_api_key: str = ""
    brevo_api_key: str = ""
    brevo_sender_email: str = ""
    brevo_sender_name: str = ""
    brevo_reply_to: str = ""

    # Behaviour
    force_mock: bool = False
    live: bool = False  # False => Brevo sandbox (validate, no real delivery)
    assume_yes: bool = False  # skip the interactive safety checkpoint
    max_companies: int = 10
    max_contacts_per_company: int = 3
    seniorities: tuple[str, ...] = DEFAULT_SENIORITIES
    # email_status values allowed through the deliverability gate
    allowed_email_status: tuple[str, ...] = ("valid", "unknown")
    out_dir: str = "runs"
    resume_dir: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            ocean_api_key=os.getenv("OCEAN_API_KEY", "").strip(),
            prospeo_api_key=os.getenv("PROSPEO_API_KEY", "").strip(),
            brevo_api_key=os.getenv("BREVO_API_KEY", "").strip(),
            brevo_sender_email=os.getenv("BREVO_SENDER_EMAIL", "").strip(),
            brevo_sender_name=os.getenv("BREVO_SENDER_NAME", "").strip(),
            brevo_reply_to=os.getenv("BREVO_REPLY_TO", "").strip(),
            force_mock=_truthy(os.getenv("FORCE_MOCK")),
            max_companies=_env_int("MAX_COMPANIES", 10),
            max_contacts_per_company=_env_int("MAX_CONTACTS_PER_COMPANY", 3),
        )

    # --- backend selection -------------------------------------------------
    def use_real_ocean(self) -> bool:
        return bool(self.ocean_api_key) and not self.force_mock

    def use_real_prospeo(self) -> bool:
        return bool(self.prospeo_api_key) and not self.force_mock

    def use_real_brevo(self) -> bool:
        return bool(self.brevo_api_key) and not self.force_mock

    def backend_summary(self) -> str:
        def tag(real: bool) -> str:
            return "real" if real else "mock"

        return (
            f"ocean={tag(self.use_real_ocean())} "
            f"prospeo={tag(self.use_real_prospeo())} "
            f"brevo={tag(self.use_real_brevo())} "
            f"send={'LIVE' if self.live else 'sandbox'}"
        )
