"""The orchestrator: one domain in, four steps, personalized mail out.

    stage 1  Ocean.io  -> lookalike companies        -> 01_companies.json
    stage 2  Prospeo   -> decision-makers + emails    -> 02_contacts.json
    (gate)   dedup + deliverability filter + checkpoint
    stage 3  Brevo     -> send                         -> 03_sent.json

Every stage persists its output, so a run can resume after a failure without
re-spending credits. Per-item failures are isolated — one bad company or
contact never crashes the run.
"""

from __future__ import annotations

import logging

from .checkpoint import summarize_and_confirm
from .config import Settings
from .email_copy import build_email
from .models import Company, Contact, SendResult
from .stages.brevo import BrevoClient
from .stages.ocean import OceanClient
from .stages.prospeo import ProspeoClient
from .store import RunStore

log = logging.getLogger("outreach.pipeline")


class Pipeline:
    def __init__(self, settings: Settings, store: RunStore):
        self.settings = settings
        self.store = store
        self.ocean = OceanClient(settings)
        self.prospeo = ProspeoClient(settings)
        self.brevo = BrevoClient(settings)

    def run(self, seed_domain: str) -> dict:
        s = self.settings
        log.info("Pipeline start: %s [%s]", seed_domain, s.backend_summary())
        self.store.init_meta(seed_domain=seed_domain, backends=s.backend_summary())

        companies = self._stage_companies(seed_domain)
        contacts = self._stage_contacts(companies)
        deliverable = self._gate(contacts)

        if not summarize_and_confirm(seed_domain, len(companies), deliverable, s):
            log.info("Aborted at checkpoint; no emails sent.")
            return {"companies": len(companies), "contacts": len(contacts),
                    "deliverable": len(deliverable), "sent": 0, "aborted": True}

        results = self._stage_send(deliverable)
        sent_ok = sum(1 for r in results if r.status in {"sent", "sandbox"})
        log.info("Done. %d/%d emails dispatched (%s).", sent_ok, len(results),
                 "live" if s.live else "sandbox")
        return {"companies": len(companies), "contacts": len(contacts),
                "deliverable": len(deliverable), "sent": sent_ok,
                "run_dir": self.store.run_dir}

    # --- stage 1 -----------------------------------------------------------
    def _stage_companies(self, seed_domain: str) -> list[Company]:
        cached = self.store.read_stage("companies")
        if cached is not None:
            log.info("Resuming: %d companies from cache.", len(cached))
            return [Company.from_dict(d) for d in cached]

        companies = self.ocean.get_lookalikes(seed_domain, self.settings.max_companies)
        log.info("Stage 1: %d lookalike companies.", len(companies))
        self.store.write_stage("companies", [c.to_dict() for c in companies])
        return companies

    # --- stage 2 -----------------------------------------------------------
    def _stage_contacts(self, companies: list[Company]) -> list[Contact]:
        cached = self.store.read_stage("contacts")
        if cached is not None:
            log.info("Resuming: %d contacts from cache.", len(cached))
            return [Contact.from_dict(d) for d in cached]

        contacts: list[Contact] = []
        for company in companies:
            try:
                found = self.prospeo.find_decision_makers(
                    company, self.settings.seniorities,
                    self.settings.max_contacts_per_company,
                )
            except Exception as exc:  # isolate per-company failures
                log.warning("Skipping %s: %s", company.domain, exc)
                continue
            log.info("  %s -> %d decision-maker(s)", company.domain, len(found))
            contacts.extend(found)

        self.store.write_stage("contacts", [c.to_dict() for c in contacts])
        return contacts

    # --- gate: dedup + deliverability -------------------------------------
    def _gate(self, contacts: list[Contact]) -> list[Contact]:
        seen: set[str] = set()
        deliverable: list[Contact] = []
        dropped_dupe = dropped_noemail = dropped_status = 0

        for c in contacts:
            if not c.email:
                dropped_noemail += 1
                continue
            if c.email_status not in self.settings.allowed_email_status:
                dropped_status += 1
                continue
            key = c.dedup_key()
            if key in seen:
                dropped_dupe += 1
                continue
            seen.add(key)
            deliverable.append(c)

        log.info(
            "Gate: %d deliverable (dropped %d dupes, %d no-email, %d bad-status).",
            len(deliverable), dropped_dupe, dropped_noemail, dropped_status,
        )
        return deliverable

    # --- stage 3 -----------------------------------------------------------
    def _stage_send(self, contacts: list[Contact]) -> list[SendResult]:
        cached = self.store.read_stage("sent")
        already = {d["email"] for d in cached} if cached else set()
        results = [SendResult.from_dict(d) for d in cached] if cached else []
        if already:
            log.info("Resuming send: %d already dispatched.", len(already))

        for c in contacts:
            if c.email in already:
                continue
            try:
                subject, html = build_email(c, self.settings.brevo_sender_name)
                result = self.brevo.send(c, subject, html)
            except Exception as exc:  # isolate per-contact failures
                log.warning("Send failed for %s: %s", c.email, exc)
                result = SendResult(email=c.email, status="error", error=str(exc))
            results.append(result)
            # Persist after every send so a crash can't lose progress.
            self.store.write_stage("sent", [r.to_dict() for r in results])

        return results
