"""Enables ``python -m outreach <domain>``."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
