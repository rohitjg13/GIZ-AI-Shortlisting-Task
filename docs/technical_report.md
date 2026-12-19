# TechDoc AI: Mobile Voice TechDoc MVP & Container Adapter

**Technical report.** GIZ AI Innovation Challenge 2027, Challenge IV. Author: Rohit J G.

## 1. Problem and scope

Technicians of an IT systems house finish an on-site job and then have to write the service report: what they
found, what they did, parts, times and status. It is often typed on a phone late in the day, and it ends up
incomplete or inconsistent. Sometimes a password that was mentioned on site ends up in the report as well.

The MVP turns a voice or text note plus the ticket from Dynamics 365 into an editable report entry. It asks short
follow-up questions when something is missing or contradictory, blocks secrets, and writes the approved report
back to Dynamics with an audit trail. The model layer is swappable: a deterministic mock, fully local models, or
any OpenAI-compatible API.

Everything in the repository is synthetic: ten tickets for made-up companies, made-up technician names, six
recordings generated with macOS text-to-speech, and one fake password for the blocker demo.

## 2. Installation

Requirements: Docker with Compose v2. For tests: Python 3.12.

```bash
docker compose up --build              # UI :8080, backend :8000/docs, mock Dynamics :8001
.venv/bin/pytest                       # 53 tests, run from the repository root
MODEL_BACKEND=local docker compose --profile local up --build   # faster-whisper + Ollama
MODEL_BACKEND=api   docker compose up --build                   # OpenAI-compatible endpoint from .env
```

The default (`mock`) needs no keys and no model downloads. `.env.example` lists every variable. API keys are only
read from the environment, and `.env` is ignored by git and Docker.

## 3. Architecture

```
 Phone / tablet browser                     Docker Compose network
 ┌────────────────────┐   /api/*   ┌──────────────────────────────────────────────┐
 │ React + Vite (TS)  │──────────▶ │ nginx (frontend)                              │
 │ MediaRecorder, chat│            │   └─▶ FastAPI backend                         │
 │ report form        │            │        ├─ Workflow ── state machine (enum)    │
 └────────────────────┘            │        │    ├─ secret blocker (every input)   │
                                   │        │    ├─ follow-up rules                │
                                   │        │    └─ ModelAdapter ─┬─ mock          │
                                   │        │                     ├─ local ─▶ Ollama (profile)
                                   │        │                     └─ api ─▶ OpenAI-compatible URL
                                   │        ├─ DynamicsClient ──▶ mock Dynamics 365 Web API
                                   │        └─ AuditLog (JSONL volume)             │
                                   └──────────────────────────────────────────────┘
```

**Frontend** (`frontend/`). React 19, Vite, TypeScript and Tailwind 4. The flow is ticket list, ticket, capture
(record, sample or typed note), transcript, chat-style follow-up, editable report, approve, then confirmation with
the audit entries. It is designed for 375 px: touch targets of at least 48 px, a sticky approve bar and native
inputs (`type=time`). Fonts are bundled so it works without internet. The UI keeps no business logic. It renders
the session the backend returns, including the current state and the open questions.

**Backend** (`backend/`). FastAPI with four parts:

- `state_machine/machine.py`: the `State` enum, an explicit transition table and a `Session` model. `Session.to()`
  rejects any transition that is not in the table, and the API turns that into HTTP 409. Every transition is
  recorded with a timestamp and a reason. The UI shows that history, which helps explain the machine in a demo.
- `app/workflow.py`: the only place that changes a session. Capture, answer, edit, confirm-redaction, approve and
  write-back are each one method.
- `state_machine/followups.py`: one `Rule` per check. Each rule has a `check(draft, ticket)` that returns a
  question and a `resolve(draft, answer, ticket)` that can read a short answer such as "14:20".
- `secrets/blocker.py`: detection, masking and redaction.

**State machine.**

| From | Allowed next states |
|---|---|
| NEW | TRANSCRIBED |
| TRANSCRIBED | EXTRACTED, SECRET_BLOCKED |
| EXTRACTED | NEEDS_FOLLOWUP, READY_FOR_REVIEW, SECRET_BLOCKED |
| NEEDS_FOLLOWUP | READY_FOR_REVIEW, SECRET_BLOCKED (stays NEEDS_FOLLOWUP while questions remain) |
| SECRET_BLOCKED | EXTRACTED, NEEDS_FOLLOWUP, READY_FOR_REVIEW (only after the technician confirms the redaction) |
| READY_FOR_REVIEW | APPROVED, NEEDS_FOLLOWUP (an edit creates a new issue), SECRET_BLOCKED |
| APPROVED | WRITTEN_BACK, FAILED, SECRET_BLOCKED (final payload scan) |
| FAILED | WRITTEN_BACK (retry) |

**Extraction loop.** After every input the workflow rebuilds the draft from the whole conversation: the
transcript plus each follow-up as `Q:`/`A:` lines. It then re-applies the answer resolvers and the technician's
hand edits, which always win, and derives the duration from start and end when none was stated. Last, it runs the
rules. With no open questions the session goes to READY_FOR_REVIEW. Otherwise the first open question is asked in
the chat, one question at a time. An answer that does not resolve its question gets that question asked again.
The form stays editable throughout, so the technician can type over any field instead of answering. The
model only runs when the conversation changes: a hand edit reuses the last (already redacted) extraction and only
re-runs the rules, so saving a field is instant even on a CPU-bound local model.

**Follow-up rules.**

| Rule | Fires when |
|---|---|
| missing_work_done / start_time / end_time / status | the required field is empty |
| resolved_but_parts_to_order | status is *resolved* but parts are still to order |
| end_before_start | end time is not after start time |
| duration_mismatch | stated duration differs from end minus start by more than 10 min (a tunable constant) |
| device_mismatch | the note names a model or asset with a number that is not the ticket's device |
| absent_customer_signoff | the customer was "not on site" but a sign-off is recorded |

**Secret blocker.** The blocker runs on the transcript, on every answer and form edit, on the extracted fields
(a model could echo something), and on the final write-back payload. It detects:

- passwords: "password is …", "pw:", "Passwort", "Kennwort lautet …"
- Wi-Fi/WLAN keys
- API keys and tokens: AWS, GitHub, Slack, `sk-…`, Google, JWT, Bearer, "token/secret/VPN key is …"
- private key blocks
- connection strings: `user:pass@host` URLs and `Password=`/`AccountKey=` pairs
- high-entropy strings: 20+ characters mixing upper case, lower case and digits, with a Shannon entropy of at
  least 3.5 bits per character

A short stop-list keeps "the password was changed" from triggering. Anything it finds is replaced by
`[REDACTED:<kind>]` *before* the text is stored, so the raw value never reaches the session, a model, a log, the
audit file or Dynamics. The technician sees only the kind and where it was found ("password, in transcript"), never any characters. The
session stays in SECRET_BLOCKED until they confirm the redaction. A test checks that the fake password never
appears in the session JSON, in what the model was sent, in the Dynamics data or in the audit file.

**Model adapters** (`adapters/`). `ModelAdapter` has `transcribe(audio) -> str` and
`extract(note, ticket) -> ReportDraft`. `get_adapter()` picks the backend from `MODEL_BACKEND`:

- `mock`: looks up the SHA-256 of the audio in the sample manifest and extracts with a regex parser. No network.
- `local`: faster-whisper (`tiny`/`base`, int8 on CPU, loaded lazily) for speech, and Ollama `/api/chat` with
  `format: json` at temperature 0 for extraction.
- `api`: `/audio/transcriptions` and `/chat/completions` with `response_format: json_object` on any
  OpenAI-compatible base URL.

`local` and `api` share one prompt (`adapters/llm.py`). It lists the JSON keys, tells the model to use only facts
the technician stated, and explains the Q/A convention and the redaction markers. Parsing is tolerant of code
fences and of loosely formatted values, such as "Pending parts", "2:30 pm" or a comma-separated string of parts.
Testing with `llama3.2:3b` showed that a small model copies ticket text and invents values. Three deterministic
guards fix that. The model gets only the ticket id, so it cannot copy the device or the problem description. A field
is dropped unless the note contains a cue for it: no "order", no parts to order; no "minutes" or "hours", no
duration; the same for status and customer presence. Spoken times ("at 1330", "8.45") become "13:30" and "8:45"
before extraction. Devices are compared by model code ("AP-5" against "AP3"), because speech-to-text misspells
brand names.

**Write-back and audit.** On approval the workflow POSTs an appointment that references the incident, then
PATCHes the incident's status and last appointment. Each call gets one audit entry, successful or not, recording
who, when, which ticket, method, path, the names of the fields written and the SHA-256 of the canonical JSON
payload. Values are never logged. A failed call moves the session to FAILED. A retry skips the appointment if it
was already created, so retries never create duplicates.

## 4. API contract

**Backend** (`:8000`, behind `/api` in the UI; OpenAPI at `/docs`):

| Method & path | Purpose |
|---|---|
| `GET /tickets`, `GET /tickets/{id}` | tickets from Dynamics |
| `GET /samples`, `GET /samples/{file}` | demo recordings (transcripts stay server-side) |
| `POST /sessions` `{ticket_id}` | new session (NEW) |
| `GET /sessions/{sid}` | full session: state, transcript, draft, questions, chat, findings, history |
| `POST /sessions/{sid}/audio` (multipart) · `/note` `{text}` | capture |
| `POST /sessions/{sid}/answer` `{text}` · `/answer-audio` (multipart) | answer the pending question |
| `PATCH /sessions/{sid}/draft` `{field: value}` | hand edit, re-checked |
| `POST /sessions/{sid}/confirm-redaction` | leave SECRET_BLOCKED |
| `POST /sessions/{sid}/approve` `{approved_by?}` · `/write-back` | approve; write back or retry |
| `GET /audit?ticket_id=` | audit entries |

Errors: 404 unknown session, 409 action not allowed in the current state, 422 invalid input, 502 when Dynamics
or the model backend fails.

**Mock Dynamics 365** (`:8001`, OData v4 style, `/api/data/v9.2`):

| Method & path | Behaviour |
|---|---|
| `GET /incidents` | `{"@odata.context": …, "value": [ticket, …]}` |
| `GET /incidents({id})` | one ticket |
| `PATCH /incidents({id})` | 204; only `td_*` custom attributes and `status` are writable |
| `POST /appointments` | 201 + `OData-EntityId` header; requires `subject`, `scheduledstart`, `scheduledend`, `regardingobjectid_incident@odata.bind` |
| `GET /appointments?ticket_id=` | created appointments |
| `POST /_mock/fail-next?count=n` | the next *n* writes return 503 (demo and tests) |

Example appointment payload and audit entry (shortened):

```json
{"subject": "Service report TKT-1001: Printer jams and streaks",
 "regardingobjectid_incident@odata.bind": "/incidents(TKT-1001)",
 "scheduledstart": "2027-03-08T09:10:00+01:00", "scheduledend": "2027-03-08T10:05:00+01:00",
 "actualdurationminutes": 55, "td_workdone": "Replaced the pickup roller …",
 "td_servicestatus": "resolved", "td_approvedby": "Jonas Beispiel"}

{"who": "Jonas Beispiel", "at": "2026-12-19T03:18:30+00:00", "ticket_id": "TKT-1001",
 "method": "POST", "path": "/api/data/v9.2/appointments",
 "fields_changed": ["actualdurationminutes", "description", "…"],
 "payload_sha256": "d2c7…", "outcome": "ok", "error": null}
```

The custom prefix `td_` stands in for a real solution publisher prefix. Against real Dynamics, `DynamicsClient`
needs an OAuth token from an Entra ID app registration (client credentials or on-behalf-of). Resolving a case
then uses the `CloseIncident` action instead of a status PATCH. Both are contained in that one class.

## 5. Scaling and deployment

The three services are stateless containers except for two things. Sessions live in an in-memory dict, and the
audit log is a JSONL file on a volume. Both are marked in the code as deliberate MVP shortcuts. Before running
more than one replica, sessions move to Redis or Postgres and the audit log moves to an append-only Postgres table
or immutable blob storage. Nothing else changes.

**Azure.**

- **Container Apps** is the default choice: one environment with three apps, built in CI and pushed to Azure
  Container Registry. The backend scales on HTTP concurrency and can scale to zero outside working hours.
  Front Door or the Container Apps ingress provides TLS, which the phone's microphone needs.
- **Secrets and identity.** Secrets live in Key Vault and are read through managed identity. Entra ID signs in
  the technicians, so `approved_by` comes from the token instead of the ticket.
- **Models.** The `api` backend points at Azure OpenAI in an EU region (Germany West Central or Sweden Central)
  through a private endpoint, which keeps data in the EU for GDPR. For `local`, Ollama and whisper run as a
  separate app on a GPU workload profile (serverless GPU) or on an AKS GPU node pool.
- **AKS** is the better fit once there are many tenants or customers need network isolation, or when the systems
  house already runs Kubernetes. Each service gets a Deployment with a HorizontalPodAutoscaler, a GPU node pool
  with taints runs the model server, KEDA scales on queue length if transcription becomes asynchronous, and
  Azure Monitor and Application Insights collect logs. Audit entries contain no values, so they can be shipped as
  they are.

**Proxmox (on-premises).** This fits customers that do not want voice data in a public cloud.

- **LXC** containers (unprivileged, with nesting enabled for Docker) run the frontend, backend and mock or a real
  Dynamics proxy, using the same compose file. They start quickly and are cheap enough for one container per
  customer.
- **A VM with GPU passthrough** (PCIe/vfio) runs Ollama and faster-whisper (`MODEL_BACKEND=local`), so the
  backends are configured with `OLLAMA_URL` pointing at that VM. With two or more Proxmox nodes, HA groups
  restart the stateless containers on another node. Sessions and the audit log go to a Postgres VM backed by
  Proxmox Backup Server.
- TLS comes from a reverse proxy (Caddy or Traefik) with an internal ACME CA or a corporate certificate.
  Technicians outside the office reach it through the company VPN or WireGuard.

**Capacity.** Extraction is one short LLM call per input. Measured on a laptop CPU inside Docker, one 20-second note
takes 20 to 30 s for transcription plus extraction with a 3B model. A single GPU serving the 3B model and whisper
brings that to a few seconds and handles dozens of technicians at once. The hosted API
moves that limit to the provider's rate limits. The mock backend serves the UI and the tests without any model.

## 6. Quality, limits and next steps

- **Tests.** 53 pytest cases run in under a second: every transition rule, each follow-up rule, eleven secret
  types, word-split spoken secrets, false-positive and masking checks, re-asked questions, hand-edit precedence, blocking at each stage,
  LLM grounding, the `api` adapter's requests, write-back payload and incident update, the audit hash, and retry without duplicates when either the POST or
  the PATCH fails. An end-to-end API test drives a sample WAV from upload to `GET /audit`.
- **Verified.** `docker compose up` with `MODEL_BACKEND=mock`: all six demo scenarios through nginx, UI at 375 px.
  `MODEL_BACKEND=local` with the compose profile (faster-whisper `base` + `llama3.2:3b`, CPU only): four recordings
  produce the same follow-up questions as the mock, and one runs through to write-back. This run found that whisper
  splits a spoken secret into words ("KX9 MP2 VQ7 ZL"); keyword-triggered secrets are now redacted to the end of the
  clause. `MODEL_BACKEND=api` against Ollama's OpenAI-compatible `/v1`: the same drafts and follow-up questions for
  typed notes; its transcription call is only tested against a stub.
- **Limits.** The mock parser only knows the synthetic device catalogue and English phrasing (the LLM backends
  handle free text and German). Overnight jobs are not modelled. There is no authentication yet. A short dictionary
  password said without a trigger like "password is" would get past the blocker.
- **Next steps.** Entra ID sign-in and the real Dynamics client; persistent sessions with an offline queue in the
  PWA; German prompts and samples; an audited "not a secret" override; an extraction accuracy benchmark for the 3B
  models on anonymised real notes.
