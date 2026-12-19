---
marp: true
paginate: true
size: 16:9
style: |
  section { background: #f2ede2; color: #1b1a17; font-family: "Barlow", "Avenir Next", "Helvetica Neue", sans-serif; font-size: 26px; padding: 56px 72px; }
  h1, h2 { font-family: "Barlow Condensed", "Avenir Next Condensed", "Arial Narrow", sans-serif; text-transform: uppercase; letter-spacing: 0.02em; color: #1b1a17; }
  h1 { font-size: 64px; line-height: 1.0; } h2 { font-size: 44px; border-bottom: 3px solid #1b1a17; padding-bottom: 8px; }
  strong { color: #c9400d; }
  code, pre { font-family: "IBM Plex Mono", Menlo, monospace; background: #fffdf7; border: 1.5px solid #d8d0bf; }
  pre { font-size: 17px; line-height: 1.35; padding: 14px 18px; border-radius: 6px; }
  table { font-size: 21px; border-collapse: collapse; } th { background: #1b1a17; color: #f2ede2; } td, th { padding: 6px 12px; border: 1px solid #d8d0bf; }
  section.lead { background: #1b1a17; color: #f2ede2; } section.lead h1 { color: #f2ede2; } section.lead h2 { color: #ff5a1f; border-color: #f2ede2; } section.lead strong { color: #ff5a1f; }
  th code { background: transparent; border: 0; color: #f2ede2; }
  section::after { font-family: "IBM Plex Mono", monospace; font-size: 14px; color: #6e685c; }
---

<!-- _class: lead -->
<!-- _paginate: false -->

# TechDoc AI
## Voice note → service report → Dynamics 365

GIZ AI Innovation Challenge 2027 · Challenge IV · Rohit J G

**Speak for 20 seconds, answer two questions, approve.** The report is complete and consistent, and it never contains a password.

<!-- Problem: reports are typed on a phone at the end of the day, so they are incomplete and inconsistent, and sometimes contain credentials. Everything shown is synthetic data. -->

---

## The flow (live demo)

1. **Ticket list → TKT-1004**, Wi-Fi access point, from mock Dynamics
2. **Record** or pick a sample → transcript
3. **Follow-up chat**: "You said resolved, but a part still needs ordering" → *Pending parts* "Note says AP5, ticket says AP3" → *It was the AP3*
4. **Review the form**: edit any field, all checks re-run
5. **Approve & write back**: appointment created, incident updated, audit entry with payload hash
6. **TKT-1007**: the note contains a fake admin password, so the **secret blocker** steps in

<!-- Demo at 375 px in device mode. If time allows: fail-next to show FAILED and retry with no duplicate appointment. -->

---

## Architecture

```
Phone browser (React, Vite, TS, Tailwind)
      │  /api  (nginx)
FastAPI backend ──────────────────────────────────────────────
  Workflow ── State machine (enum + transition table, 409 on illegal moves)
     ├─ Secret blocker      on transcript · answers · edits · model output · payload
     ├─ Follow-up rules     check() → short question, resolve() ← short answer
     └─ ModelAdapter        transcribe(audio) · extract(note, ticket)
           mock │ local: faster-whisper + Ollama │ api: OpenAI-compatible
  DynamicsClient ──▶ mock Dynamics 365 Web API (OData v9.2: incidents, appointments)
  AuditLog       ──▶ append-only JSONL: who · when · ticket · fields · sha256
```

Three containers, `docker compose up`, no keys needed. Ollama runs under an optional profile.

---

## State machine and follow-up questions

```
NEW → TRANSCRIBED → EXTRACTED → NEEDS_FOLLOWUP ⇄ answer → READY_FOR_REVIEW → APPROVED → WRITTEN_BACK
          any input with a secret → SECRET_BLOCKED (until confirmed)      write error → FAILED → retry
```

| Asks when | Example question |
|---|---|
| Required field missing | "What time did you finish?" |
| Resolved, but parts to order | "Resolved or pending parts?" |
| End before start | "When did you start and finish?" |
| Duration ≠ end − start (> 10 min) | "Duration says 180 min, but 14:00–15:00 is 60 min. Use 60?" |
| Device ≠ ticket device | "Note says AP5, ticket says AP3. Which one?" |
| Customer absent, but signed off | "Who signed off?" |

Every answer re-runs extraction over the whole conversation. Hand edits always win.

---

## Trust: secret blocker and audit log

- Detects passwords (incl. *Kennwort*, `pw:`), Wi-Fi keys, API keys and tokens, private keys, connection strings and high-entropy strings
- **Redacts before storing**: the raw value never reaches the session, the model, logs, audit or Dynamics, and the technician sees only the kind ("password, in transcript"), not a single character
- Found in testing: whisper writes a spoken key as `KX9 MP2 VQ7 ZL`, so redaction now runs to the **end of the clause**. There is a regression test for it.
- Scanned again on the final payload before anything is sent
- Audit entry per write (POST appointment, PATCH incident): who, when, ticket, **field names only**, SHA-256 of the payload, outcome. Retry never duplicates the appointment.

---

## One interface, three backends, two clouds

| `MODEL_BACKEND` | STT | Extraction |
|---|---|---|
| `mock` | SHA-256 → canned transcript | rule parser (tests, demo) |
| `local` | faster-whisper tiny/base, CPU int8 | Ollama llama3.2:3b / qwen2.5:3b |
| `api` | `/audio/transcriptions` | `/chat/completions`, JSON mode |

- **Azure**: Container Apps (scale to zero, managed TLS), Key Vault and managed identity, Azure OpenAI in an EU region via private endpoint. **AKS** with a GPU node pool and HPA/KEDA for many tenants.
- **Proxmox**: LXC per service or per customer, a VM with GPU passthrough for Ollama and whisper, Postgres and Proxmox Backup Server for sessions and audit. Voice data stays on-premises.

---

## Results and next steps

- **53 pytest tests**, under 1 s: transitions, every rule, eleven secret types, LLM grounding, write-back, audit hash and retry
- `docker compose up` verified with the mock; all six demo scenarios run through nginx; UI checked at 375 px
- `MODEL_BACKEND=local` verified (faster-whisper + llama3.2:3b, CPU): same follow-up questions as the mock. To get there, small-model output is **grounded** in the note (ticket id only in the prompt; values without a cue in the note are dropped)

**Limits:** no auth yet, in-memory sessions, the mock parser is English-only, no overnight jobs

**Next:** Entra ID sign-in and the real Dynamics client (`CloseIncident`) · Postgres sessions and audit · offline PWA queue · German prompts · an audited "not a secret" override · accuracy benchmark on anonymised notes

<!-- Close: model-agnostic, so the systems house can start with a hosted API and move on-prem without code changes. -->
