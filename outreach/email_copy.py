"""Personalized outreach copy generation.

Produces a subject + short HTML body tailored to the contact's first name,
role, and company. The angle is intentionally specific (references their role
and that we work with similar companies in their space) rather than a generic
blast — that's the "sharp email copy" the brief rewards.

Edit ``SUBJECTS`` / ``BODY_TEMPLATE`` to change the pitch; nothing else needs
to change.
"""

from __future__ import annotations

import html as _html

from .models import Contact

SUBJECTS = [
    "Quick idea for {company}",
    "{first_name} - a thought on {company}'s outreach",
    "Helping teams like {company} automate outreach",
]

BODY_TEMPLATE = """\
<p>Hi {first_name},</p>

<p>I came across {company} while looking at fast-moving teams in your space,
and your work as {role} stood out.</p>

<p>We build automated outreach pipelines — one input, and the system sources
lookalike accounts, finds the right decision-makers, and sends personalized
mail end to end. Teams like {company} use it to skip the manual prospecting
grind entirely.</p>

<p>Worth a 15-minute look? Happy to show a live run against a domain of your
choosing.</p>

<p>Best,<br>{sender}</p>
"""


def _first_name(contact: Contact) -> str:
    return contact.first_name or (contact.full_name.split(" ")[0] if contact.full_name else "there")


def _role(contact: Contact) -> str:
    title = (contact.job_title or "").strip()
    return title if title else "a leader there"


def _company(contact: Contact) -> str:
    return contact.company_name or contact.company_domain or "your company"


def build_email(contact: Contact, sender_name: str) -> tuple[str, str]:
    """Return ``(subject, html_body)`` personalized for this contact.

    Selection of the subject line is deterministic (hash of the email) so the
    same contact always gets the same copy across reruns.
    """
    first = _first_name(contact)
    company = _company(contact)
    role = _role(contact)

    idx = sum(ord(c) for c in (contact.email or first)) % len(SUBJECTS)
    subject = SUBJECTS[idx].format(first_name=first, company=company)

    body = BODY_TEMPLATE.format(
        first_name=_html.escape(first),
        company=_html.escape(company),
        role=_html.escape(role),
        sender=_html.escape(sender_name or "The team"),
    )
    return subject, body
