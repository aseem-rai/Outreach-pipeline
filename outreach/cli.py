"""Command-line entrypoint: ``python -m outreach <domain> [flags]``."""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timezone

from .config import DEFAULT_SENIORITIES, Settings
from .pipeline import Pipeline
from .store import RunStore


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="outreach",
        description="Automated cold-outreach pipeline: one domain in, "
                    "personalized emails out (Ocean.io -> Prospeo -> Brevo).",
    )
    p.add_argument("domain", nargs="?", help="seed company domain, e.g. stripe.com")
    p.add_argument("--live", action="store_true",
                   help="actually deliver via Brevo (default: sandbox, no delivery)")
    mock = p.add_mutually_exclusive_group()
    mock.add_argument("--mock", action="store_true", help="force all stages to mock")
    mock.add_argument("--real", action="store_true",
                      help="force real backends (errors if a key is missing)")
    p.add_argument("--max-companies", type=int, help="cap lookalike companies")
    p.add_argument("--max-contacts-per-company", type=int, help="cap contacts per company")
    p.add_argument("--seniorities", help="comma list, default: " + ",".join(DEFAULT_SENIORITIES))
    p.add_argument("--resume", metavar="RUN_DIR", help="resume a previous run directory")
    p.add_argument("--yes", action="store_true", help="skip the interactive checkpoint")
    p.add_argument("--out", default="runs", help="output root for run folders")
    p.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    return p


def _apply_args(settings: Settings, args: argparse.Namespace) -> None:
    if args.mock:
        settings.force_mock = True
    if args.real:
        # Use real backends; missing keys are reported by _check_real_ready.
        settings.force_mock = False
    settings.live = args.live
    settings.assume_yes = args.yes
    settings.out_dir = args.out
    settings.resume_dir = args.resume or ""
    if args.max_companies is not None:
        settings.max_companies = args.max_companies
    if args.max_contacts_per_company is not None:
        settings.max_contacts_per_company = args.max_contacts_per_company
    if args.seniorities:
        settings.seniorities = tuple(s.strip().lower() for s in args.seniorities.split(",") if s.strip())


def _check_real_ready(settings: Settings, force_real: bool) -> list[str]:
    """When --real is forced, list any stages missing their key."""
    if not force_real:
        return []
    missing = []
    if not settings.ocean_api_key:
        missing.append("OCEAN_API_KEY")
    if not settings.prospeo_api_key:
        missing.append("PROSPEO_API_KEY")
    if not settings.brevo_api_key:
        missing.append("BREVO_API_KEY")
    return missing


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )

    settings = Settings.from_env()
    _apply_args(settings, args)

    missing = _check_real_ready(settings, args.real)
    if missing:
        print(f"--real requires keys for: {', '.join(missing)} (set them in .env)", file=sys.stderr)
        return 2

    # Resolve seed domain (resume can recover it from run state).
    if args.resume:
        store = RunStore.open(args.resume)
        seed = args.domain or store.read_state().get("seed_domain", "")
        if not seed:
            print("Could not determine seed domain for resume; pass it explicitly.", file=sys.stderr)
            return 2
    else:
        if not args.domain:
            print("Provide a seed domain, e.g. `python -m outreach stripe.com`.", file=sys.stderr)
            return 2
        seed = args.domain.strip().lower()
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        store = RunStore.create(settings.out_dir, seed, timestamp)

    if settings.live and not settings.use_real_brevo():
        print("--live needs a real Brevo backend (set BREVO_API_KEY; don't use --mock).", file=sys.stderr)
        return 2

    summary = Pipeline(settings, store).run(seed)
    print(f"\nRun artifacts: {store.run_dir}")
    print(f"Summary: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
