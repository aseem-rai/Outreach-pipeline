# Automated Outreach Pipeline

One input — a company domain — and the system runs the whole cold-outreach
chain on its own, with a single safety checkpoint before any email fires.

```
   stripe.com
       |
   [1] Ocean.io   ->  lookalike company domains
       |
   [2] Prospeo    ->  decision-makers + LinkedIn + verified work email
       |
   (gate)            dedup + deliverability filter + safety checkpoint
       |
   [3] Brevo      ->  personalized outreach email sent
```

> **Note on stages:** the original brief had a 4th tool (Eazyreach) to turn
> LinkedIn URLs into emails. Per the latest guidance, Eazyreach is dropped and
> **Prospeo returns the email directly**, so it covers both "find people" and
> "resolve email." Three stages, same hands-off chain.

## Quick start

```bash
pip install -r requirements.txt

# Runs end to end on deterministic MOCK data — no keys needed.
python -m outreach stripe.com
```

You'll see the four steps run, a **safety checkpoint** summarizing exactly who
is about to be emailed, and (on confirm) the sends. Nothing is delivered in
mock/sandbox mode.

## Going live with real APIs

1. `cp .env.example .env` and fill in your keys:
   - `OCEAN_API_KEY` — Ocean.io → Settings → API tokens
   - `PROSPEO_API_KEY` — app.prospeo.io → API (sent as the `X-KEY` header)
   - `BREVO_API_KEY` — app.brevo.com → SMTP & API → API Keys
   - `BREVO_SENDER_EMAIL` / `BREVO_SENDER_NAME` — **must be a verified sender /
     authenticated domain** on your Brevo account, or sends fail with
     `400 invalid_parameter`.

2. **Confirm the real response shapes** (Ocean.io's API docs are login-gated and
   Prospeo's field names vary). The probe prints raw JSON so you can verify the
   parsers:
   ```bash
   python -m outreach.probe prospeo stripe.com
   python -m outreach.probe ocean stripe.com
   ```
   If Ocean.io's endpoint or fields differ from the default, set
   `OCEAN_SIMILAR_URL` in `.env` and/or adjust `OceanClient._parse`.

3. Run for real. A stage automatically uses its **real** backend when its key is
   present; any stage without a key falls back to mock — so you can go live one
   stage at a time.
   ```bash
   # Real sourcing + real Prospeo, but Brevo still SANDBOX (validates, no delivery):
   python -m outreach stripe.com

   # Actually deliver (respects Brevo's 300/day free-plan cap):
   python -m outreach stripe.com --live
   ```

## Useful flags

| Flag | Effect |
|------|--------|
| `--live` | Actually deliver via Brevo. Default is **sandbox** (`X-Sib-Sandbox: drop`). |
| `--mock` / `--real` | Force all stages mock, or force real (errors if a key is missing). |
| `--max-companies N` | Cap lookalike companies (default 10). |
| `--max-contacts-per-company N` | Cap decision-makers per company (default 3). |
| `--seniorities c_suite,vp,...` | Which titles count as decision-makers. |
| `--resume runs/<domain>/<ts>` | Resume a run after a crash/rate-limit — skips completed stages. |
| `--yes` | Skip the interactive checkpoint (for automation). |
| `-v` | Debug logging. |

## How it's built (one stage = one module)

```
outreach/
  cli.py            argparse entrypoint + backend/flag wiring
  pipeline.py       orchestrator: runs stages, dedup/gate, checkpoint, resume
  config.py         .env + flags -> Settings; decides real vs mock per stage
  models.py         Company / Contact / SendResult (JSON round-trip)
  http.py           shared retry/backoff + 429/Retry-After handling
  store.py          run-folder persistence + resume
  email_copy.py     personalized subject + HTML
  checkpoint.py     pre-send summary + confirmation
  probe.py          raw-response inspector for the gated APIs
  stages/
    ocean.py        stage 1 — get_lookalikes()
    prospeo.py      stage 2 — find_decision_makers()
    brevo.py        stage 3 — send()
  backends/
    mock_data.py    deterministic fake data (seeded by domain)
```

Each run is persisted under `runs/<domain>/<timestamp>/`:
`01_companies.json`, `02_contacts.json`, `03_sent.json`, `run_state.json`.

## Resilience & judgment

- **Rate limits:** retries with exponential backoff + jitter, honoring
  `Retry-After` and Brevo's `x-sib-ratelimit-reset`.
- **Partial failures isolated:** one bad company/contact logs a warning and is
  skipped — the run never crashes. Sends are persisted after each one, so a
  resume never double-sends.
- **De-duplication:** contacts deduped by email (falling back to LinkedIn URL),
  so the same person at two companies is mailed once.
- **Deliverability gate:** only `valid` / `unknown` emails proceed; `invalid` and
  `risky` (catch-all) are dropped (configurable in `config.py`).
- **Safety checkpoint:** prints who will be emailed and in which mode, and
  requires confirmation before sending. Sandbox is the default.

## API reference notes

- **Brevo** — `POST https://api.brevo.com/v3/smtp/email`, header `api-key`.
  Sandbox via `headers: {"X-Sib-Sandbox": "drop"}`. Free plan = 300 emails/day.
- **Prospeo** — two-step, header `X-KEY` (the old `domain-search` is removed):
  `POST /search-person` (filter by `company.websites` + `person_seniority`)
  returns people + `linkedin_url` + `person_id` (no email); then
  `POST /enrich-person` with `{data:{person_id}}` returns the verified `email`.
  Billing: 1 credit/search + 1 credit/verified email.
- **Ocean.io** — bearer token; similar-companies endpoint is login-gated, hence
  the configurable URL + defensive parser. Credits consumed per result.
