"""Stage 3 — Brevo: send a personalized transactional email per contact.

Endpoint: ``POST https://api.brevo.com/v3/smtp/email`` (auth header ``api-key``).
Success returns ``201`` with ``{"messageId": ...}``.

Safety: unless the run is ``--live``, every send carries the
``X-Sib-Sandbox: drop`` header — Brevo validates the request fully but delivers
nothing and consumes no credits. The mock backend sends nothing at all.

The sender must be a verified sender / authenticated domain on the account or
sends fail with ``400 invalid_parameter``.
"""

from __future__ import annotations

import logging

from ..config import Settings
from ..http import HttpError, request_json
from ..models import Contact, SendResult

log = logging.getLogger("outreach.brevo")

BREVO_SEND_URL = "https://api.brevo.com/v3/smtp/email"


class BrevoClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.real = settings.use_real_brevo()

    def send(self, contact: Contact, subject: str, html: str) -> SendResult:
        """Send one email. Honors sandbox vs live and the mock backend."""
        if not self.real:
            log.info("[mock] would send to %s: %r", contact.email, subject)
            return SendResult(email=contact.email, status="sandbox", subject=subject,
                              message_id="mock-" + contact.dedup_key()[:8])
        return self._real_send(contact, subject, html)

    def _real_send(self, contact: Contact, subject: str, html: str) -> SendResult:
        s = self.settings
        reply_to = s.brevo_reply_to or s.brevo_sender_email
        payload: dict[str, object] = {
            "sender": {"name": s.brevo_sender_name, "email": s.brevo_sender_email},
            "to": [{"email": contact.email, "name": contact.display_name()}],
            "replyTo": {"email": reply_to, "name": s.brevo_sender_name},
            "subject": subject,
            "htmlContent": html,
            "tags": ["cold-outreach"],
        }
        if not s.live:
            payload["headers"] = {"X-Sib-Sandbox": "drop"}

        headers = {
            "api-key": s.brevo_api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        try:
            data = request_json("POST", BREVO_SEND_URL, headers=headers, json=payload)
        except HttpError as exc:
            return SendResult(email=contact.email, status="error", subject=subject,
                              error=_brevo_error(exc))

        message_id = data.get("messageId", "") if isinstance(data, dict) else ""
        status = "sent" if s.live else "sandbox"
        return SendResult(email=contact.email, status=status, subject=subject,
                          message_id=message_id)


def _brevo_error(exc: HttpError) -> str:
    body = exc.body
    if isinstance(body, dict):
        code = body.get("code", "")
        msg = body.get("message", "")
        hint = ""
        if code == "invalid_parameter":
            hint = " (is BREVO_SENDER_EMAIL a verified sender?)"
        elif exc.status == 401 and "IP address" in str(msg):
            hint = " (authorise this IP at app.brevo.com/security/authorised_ips)"
        elif exc.status == 401:
            hint = " (check BREVO_API_KEY)"
        elif code == "account_under_validation":
            hint = " (new Brevo account still pending review)"
        return f"{exc.status} {code}: {msg}{hint}"
    return str(exc)
