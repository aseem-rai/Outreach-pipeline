"""The safety checkpoint shown before any email fires.

Prints a summary of exactly what is about to be sent (and in which mode), then
asks for explicit confirmation. ``--yes`` bypasses the prompt for automation;
``--live`` is what flips real delivery on. In sandbox mode the prompt makes
clear that nothing will actually be delivered.
"""

from __future__ import annotations

import sys

from .config import Settings
from .models import Contact


def summarize_and_confirm(
    seed_domain: str,
    n_companies: int,
    contacts: list[Contact],
    settings: Settings,
) -> bool:
    mode = "LIVE - emails will really be delivered" if settings.live else \
        "SANDBOX - validated by Brevo but NOT delivered"

    print()
    print("=" * 64)
    print("  SAFETY CHECKPOINT - review before sending")
    print("=" * 64)
    print(f"  Seed domain        : {seed_domain}")
    print(f"  Lookalike companies: {n_companies}")
    print(f"  Deliverable emails : {len(contacts)}")
    print(f"  Send mode          : {mode}")
    print(f"  Backends           : {settings.backend_summary()}")
    print("-" * 64)
    for c in contacts[:10]:
        print(f"  -> {c.email:<38} {c.display_name()} ({c.job_title or 'n/a'})")
    if len(contacts) > 10:
        print(f"  ... and {len(contacts) - 10} more")
    print("=" * 64)

    if not contacts:
        print("  Nothing to send. Stopping.")
        return False

    if settings.assume_yes:
        print("  --yes supplied: proceeding without prompt.")
        return True

    if not sys.stdin.isatty():
        print("  Non-interactive stdin and no --yes: refusing to send. Stopping.")
        return False

    verb = "SEND" if settings.live else "run sandbox sends for"
    answer = input(f"\n  Proceed to {verb} {len(contacts)} email(s)? [y/N] ").strip().lower()
    return answer in {"y", "yes"}
