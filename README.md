# TechDoc AI: Mobile Voice TechDoc MVP & Container Adapter

GIZ AI Innovation Challenge 2027, Challenge IV (TechDoc AI for on-site IT service).

A field technician opens a ticket on their phone, speaks or types what they did, answers a few short follow-up
questions, checks the generated service report and approves it. The report is written back to Dynamics 365
(here: a mock of its Web API), and every write lands in an audit log. Credentials that slip into the note are
caught and removed before anything is stored or sent to a model.

All data in this repository is synthetic: companies, people, devices, tickets, recordings and the "password" in
the demo recording are made up.

## Run it (one command)

```bash
docker compose up --build
```

| What | URL |
|---|---|
| Phone UI | http://localhost:8080 (open DevTools device mode at 375 px, or a tablet) |
| Backend API + Swagger | http://localhost:8000/docs |
| Mock Dynamics 365 Web API | http://localhost:8001/api/data/v9.2/incidents |
| Audit log | http://localhost:8000/audit |

This uses `MODEL_BACKEND=mock` (the default): deterministic transcription and extraction, no model downloads,
no API keys. To reset between demo runs without restarting (or re-downloading local models, which `down -v` would
delete):

```bash
docker compose exec backend sh -c ': > /data/audit.jsonl'   # empty the audit log
curl -X POST localhost:8001/_mock/reset                      # re-seed the mock Dynamics tickets
```

The browser only allows microphone recording on `https://` or `localhost`. On a real phone use a tunnel with TLS,
or demo with the bundled sample recordings.

## Switch the model backend

One interface (`transcribe(audio) -> str`, `extract(note, ticket) -> ReportDraft`), one class per backend, picked by
the `MODEL_BACKEND` environment variable. Copy `.env.example` to `.env` to set the values below.

| `MODEL_BACKEND` | Speech-to-text | Extraction | Start with |
|---|---|---|---|
| `mock` (default) | canned transcript per sample WAV (SHA-256 lookup) | rule-based parser | `docker compose up` |
| `local` | faster-whisper `tiny`/`base` on CPU | Ollama, `llama3.2:3b` or `qwen2.5:3b` | `MODEL_BACKEND=local docker compose --profile local up --build` |
| `api` | `POST {base}/audio/transcriptions` | `POST {base}/chat/completions` (JSON mode) | `MODEL_BACKEND=api docker compose up --build` |

- `local`: the `local` profile adds an `ollama` container and a one-shot `ollama-pull` that downloads
  `OLLAMA_MODEL` and preloads it. Ollama keeps it in memory (`OLLAMA_KEEP_ALIVE=-1`), so only startup pays the
  load, which takes minutes on CPU. The whisper model downloads on first use into the `model-cache` volume. Choose the size with
  `WHISPER_MODEL=tiny|base`.
- `api`: any OpenAI-compatible endpoint (Azure OpenAI, a vLLM server, Ollama's `/v1`, ...). Set
  `LLM_API_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` and optionally `STT_API_MODEL` in `.env`. Keys are only ever
  read from the environment. Verified end to end with OpenAI (`whisper-1` for speech, `gpt-4.1-mini` for
  extraction): about 5 s per note and 2 s per answer. Note that in this mode the audio reaches the provider's
  speech-to-text before the secret blocker can see the text.

`--build` matters when you switch to `local`: the backend image installs faster-whisper only when built with
`MODEL_BACKEND=local`.

## Run the tests

```bash
uv venv .venv --python 3.12            # or: python3.12 -m venv .venv
uv pip install -r backend/requirements-dev.txt   # or: .venv/bin/pip install -r ...
.venv/bin/pytest                        # run from the repository root
```

55 tests covering the state machine, every follow-up rule, the secret blocker, LLM output grounding, write-back, retry and the audit log.
Run them from the repository root: `backend/secrets/` must not shadow Python's standard `secrets` module, so
`backend/` is never put on `sys.path` by itself.

## Run without Docker (development)

```bash
.venv/bin/uvicorn mock_dynamics.main:app --port 8001 &
.venv/bin/uvicorn backend.app.main:app --port 8000 &
cd frontend && npm install && npm run dev        # http://localhost:5173, proxies /api to :8000
```

## Demo scenarios

| Sample recording | Ticket | What it shows |
|---|---|---|
| `tkt1001_complete.wav` | TKT-1001 | Happy path: straight to review, approve, write-back, audit entry |
| `tkt1002_missing_info.wav` | TKT-1002 | Missing end time and status: two follow-up questions |
| `tkt1004_contradictions.wav` | TKT-1004 | "Resolved" but parts to order; note names AP5, ticket says AP3 |
| `tkt1005_time_signoff.wav` | TKT-1005 | End before start; sign-off while the customer was not on site |
| `tkt1006_duration.wav` | TKT-1006 | Stated duration (3 h) does not match 14:00 to 15:00 |
| `tkt1007_secret.wav` | TKT-1007 | Fake admin password and VPN key: secret blocker |

Failed write-back and retry: `curl -X POST "localhost:8001/_mock/fail-next?count=1"` before approving.

No signal on site: open a ticket, then set Chrome DevTools → Network to **Offline** and submit a voice or typed
note. It is kept on the phone (IndexedDB, "Saved on this phone") and uploads by itself when the connection is
back, also after the tab was closed and the job reopened. The stored copy is deleted once it is uploaded.

## Repository layout

```
backend/
  app/            FastAPI routes, workflow, Dynamics client, audit log, models
  adapters/       ModelAdapter interface + mock / local / api backends, shared LLM prompt, rule parser
  state_machine/  State enum + transition table, follow-up rules
  secrets/        secret blocker (detect, mask, redact)
  tests/          pytest suite
mock_dynamics/    mock Dynamics 365 Web API (OData-style) + seed/tickets.json (10 synthetic tickets)
frontend/         React + Vite + TypeScript + Tailwind, served by nginx in Docker
samples/audio/    6 TTS-generated technician notes + manifest (regenerate: python3 samples/generate_audio.py)
docs/             technical report (MD + PDF) and demo slides
```

## Documentation

- [docs/technical_report.md](docs/technical_report.md) (PDF alongside): installation, architecture, API contract,
  scaling on Azure and Proxmox
- [docs/slides.md](docs/slides.md) (PDF alongside): 7 slides for the live demo
