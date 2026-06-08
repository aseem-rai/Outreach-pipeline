"""Automated cold-outreach pipeline: one domain in, personalized emails out.

Stages:
    1. Ocean.io  -> lookalike company domains
    2. Prospeo   -> decision-makers + LinkedIn + verified work email
    3. Brevo     -> send personalized outreach

Each stage exposes one client with one high-level method, backed by a
swappable mock/real backend. See ``outreach.pipeline`` for the orchestration.
"""

__version__ = "0.1.0"
