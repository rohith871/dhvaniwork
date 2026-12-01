# DhvaniWork (ध्वनिवर्क)

**Voice-First Operational Work & Settlement Engine for India's Blue-Collar Workforce**

[![Live Demo](https://img.shields.io/badge/Live_Demo-172--128--33--80.sslip.io-10B981?style=flat&logo=googlechrome&logoColor=white)](https://172-128-33-80.sslip.io)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12+-3776AB?style=flat&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=flat&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1?style=flat&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Groq Cloud](https://img.shields.io/badge/Groq-Whisper_%26_Llama_3.3-F55036?style=flat)](https://groq.com/)
[![Edge-TTS](https://img.shields.io/badge/Edge--TTS-Neural_Voices-0078D7?style=flat)](https://github.com/rany2/edge-tts)
[![Docker](https://img.shields.io/badge/Docker-Compose_Ready-2496ED?style=flat&logo=docker&logoColor=white)](./docker-compose.yml)

**Live Deployment:** [https://172-128-33-80.sslip.io](https://172-128-33-80.sslip.io)

---

## 1. Overview & Problem Statement

Across India, over 400 million daily-wage workers (*coolies*, shramiks, masons, loaders, painters, and helpers) rely on informal morning labor *chowks* (*nakas*) to find work. They face three systemic barriers:

1. **Digital Literacy & Script Exclusion:** Existing job portals depend on complex text forms and English-centric UIs, excluding workers who cannot read or write.
2. **Uncertainty & Overbooking:** Workers travel long distances only to find all seats filled or job locations mismatched.
3. **Wage Disputes & Lack of Accountability:** Cash settlements leave no audit trail, and workers have no safe way to report non-payment or illegal brokerage fees.

**DhvaniWork** solves this with an **ambient, voice-first operational engine** that works purely over voice and DTMF keypad:

- **Multilingual Voice Calls (Bhasha-First):** Workers and employers speak naturally in **Hindi (हिन्दी)**, **Telugu (తెలుగు)**, **Malayalam (മലയാളം)**, or **English**, with native-script prompts (`native_prompts.py`) so neural TTS pronounces regional languages cleanly.
- **Deterministic PostgreSQL State Machine:** Every call turn is persisted in PostgreSQL (`call_sessions`), preventing LLM hallucinations, skipped questions, or duplicate bookings—backed by fuzzy multilingual normalization (`textnorm.py`) when ASR transcribes regional accents or scripts.
- **Atomic Seat-Locked Booking & Boundary Guard:** Row-level `FOR UPDATE` locking guarantees zero overbooking, while `allow_cross_state=False` protects local labor pools by default.
- **Employer Trust & Worker Complaint Rail:** Workers can press **`0`** at any point during or after a call to file a complaint (`not_paid`, `fee_demanded`, `other`). Employers with complaints from **2+ distinct workers** are automatically hidden from job search results (`trust.py`).
- **Two-Sided Verified Payouts:** Voice attendance check-in, dual-confirmed UPI settlement, dispute tracking, and an immutable `work_history` earnings ledger.

---

## 2. End-to-End Architecture & Pipeline

```
[ Worker / Employer Voice + Keypad ]
                 │
                 ▼
┌─────────────────────────────────┐
│ Browser Mic + VAD + Barge-In    │  MediaRecorder + Web Audio RMS silence detection
│ (demo-ui/index.html)            │  Interruptible multilingual greeting; DTMF '0' = complaint
└────────────────┬────────────────┘
                 │ audio/webm (multipart)
                 ▼
┌─────────────────────────────────┐
│ POST /voice/transcribe          │  Groq Whisper (whisper-large-v3-turbo)
│ (Multilingual ASR)              │  Auto-detect on GREETING, locked ISO code afterwards
└────────────────┬────────────────┘
                 │ transcript text
                 ▼
┌─────────────────────────────────┐
│ POST /sim/turn                  │  PostgreSQL-backed deterministic state machine
│ (state_machine.py)              │  Worker:   GREETING → ASK_NAME → ... → CONFIRM_APPLY → APPLIED_END
│                                 │  Employer: GREETING → ASK_WORK_TYPE → ... → CONFIRM_JOB → POSTED_END
└────────────────┬────────────────┘
                 │
                 ├──► Groq NLU (llama-3.3-70b-versatile) + deterministic/fuzzy fallback (textnorm.py)
                 ├──► Geographic Top-K Matcher (matcher.py) — open seats, same-state & trust filters
                 ├──► Localized SMS Logs (sms_logs) — dispatched to both worker & employer
                 │
                 ▼
┌─────────────────────────────────┐
│ GET /voice/tts                  │  Microsoft Edge Neural Voices (edge-tts)
│ (Native-Script Neural Audio)    │  hi-IN-SwaraNeural · te-IN-ShrutiNeural
│                                 │  ml-IN-SobhanaNeural · en-IN-NeerjaNeural
└────────────────┬────────────────┘
                 │ audio/mpeg stream
                 ▼
[ Playback + Auto Re-Arming ] ──► Mic muted during TTS playback to prevent self-triggering
```

---

## 3. Core Guardrails & Safety Mechanisms

| Guardrail | Location | Behavior |
| :--- | :--- | :--- |
| **Atomic Seat Locking** | `state_machine.py` (`CONFIRM_APPLY`), `jobs.py` | Uses PostgreSQL `SELECT ... FOR UPDATE` row locking to increment `seats_filled` safely under concurrent requests and blocks booking when `seats_filled >= seats_total`. |
| **Duplicate Booking Prevention** | `state_machine.py` | A worker cannot occupy two seats on the same job (`ON CONFLICT (job_id, worker_id)`), and duplicate employer SMS alerts are suppressed. |
| **Employer Trust & Auto-Hide** | `trust.py`, `jobs.py`, `matcher.py` | Tracks `completed_jobs`, `complaints`, and `fee_reports`. Employers are tagged `trusted`, `phone_verified`, or `new`, and automatically hidden from search once `HIDE_AT = 2` distinct workers complain. |
| **Keypad `0` Complaint Rail** | `state_machine.py`, `demo-ui/index.html` | Pressing `0` mid-call or post-booking files a localized complaint against the booked employer and closes the call politely. |
| **Local Boundary Guard** | `matcher.py`, `state_machine.py` | Enforces `allow_cross_state=False` by default so out-of-state applications do not displace local labor pools. |
| **Strict Answer Validation** | `state_machine.py`, `textnorm.py` | Rejects Whisper noise, invalid dates/times, or empty answers instead of silently substituting defaults; re-asks clearly in the caller's locked language. |
| **Greeting Barge-In & Self-Mute** | `demo-ui/index.html` | Callers can interrupt the multi-language greeting immediately by speaking; microphone recording is paused during agent TTS playback. |

---

## 4. Repository Structure

```
dhvaniwork/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI app, CORS, idempotent schema startup check
│   │   ├── config.py                # Environment configuration (pydantic / python-dotenv)
│   │   ├── db.py                    # psycopg3 connection & dict_row context manager
│   │   ├── models/
│   │   │   └── schemas.py           # Pydantic request schemas
│   │   ├── routers/
│   │   │   ├── admin.py             # GET /admin/stats (KPIs, jobs, apps, complaints, ledger)
│   │   │   ├── jobs.py              # /jobs/top-k, /applications/{id}/hire, /attendance, /payments/confirm, /complaints
│   │   │   ├── sim.py               # POST /sim/turn
│   │   │   └── voice.py             # POST /voice/transcribe, GET /voice/tts
│   │   └── services/
│   │       ├── state_machine.py     # Persistent Worker & Employer voice dialogue engine
│   │       ├── voice.py             # Groq Whisper ASR, Llama 3.3 NLU, Edge-TTS synthesis
│   │       ├── matcher.py           # Locality-aware Top-K job search + trust filtering
│   │       ├── native_prompts.py    # Native-script prompts & SMS templates (en/hi/te/ml)
│   │       ├── textnorm.py          # Multilingual alias normalization & fuzzy matching
│   │       └── trust.py             # Employer trust scoring & complaint-based auto-hide
│   ├── sql/
│   │   └── schema.sql               # PostgreSQL 16 DDL (users, jobs, applications, call_sessions, payments, disputes, complaints, work_history, sms_logs)
│   ├── tests/
│   │   ├── fake_db.py               # In-memory DB test double for offline verification
│   │   └── test_flow_offline.py     # 73-case offline dialogue, booking, SMS & complaint suite
│   ├── Dockerfile                   # Python 3.12-slim container image
│   └── requirements.txt             # Python dependencies
├── demo-ui/
│   ├── index.html                   # Dual-phone voice simulator + live ledger & trust cards
│   ├── classic.html                 # Classic simulator layout
│   ├── app.js / styles.css          # Legacy modular UI assets
│   └── tests/
│       └── call_engine_sim.js       # 7-case UI call-engine & barge-in simulation suite
├── docker-compose.yml               # PostgreSQL 16 + FastAPI backend + Nginx UI stack
├── .env.example                     # Environment template
├── CHANGES.md                       # Changelog for multilingual voice & complaint updates
├── DEPLOY_AND_GITHUB.md             # Deployment & contribution notes
└── README.md
```

---

## 5. Quick Start

### Option A: Docker Compose (Recommended)

Requires **Docker** and a free **Groq API Key** from [console.groq.com/keys](https://console.groq.com/keys).

1. **Clone & configure `.env`:**
   ```bash
   git clone https://github.com/rohith871/dhvaniwork.git
   cd dhvaniwork
   cp .env.example .env
   ```
   Set `GROQ_API_KEY` in `.env` (Docker Compose sets `DATABASE_URL` automatically for the `db` service):
   ```ini
   GROQ_API_KEY=gsk_your_groq_api_key_here
   GROQ_MODEL=llama-3.3-70b-versatile
   ```

2. **Start PostgreSQL 16, FastAPI Backend, and Nginx UI:**
   ```bash
   docker compose up --build
   ```

3. **Open the app:**
   - **Demo UI:** `http://localhost:3000`
   - **Backend Health:** `http://localhost:8000/health`
   - **Swagger API Docs:** `http://localhost:8000/docs`

---

### Option B: Local Development (Windows PowerShell + PostgreSQL)

#### Prerequisites
- **Python 3.12+**
- **PostgreSQL 14–16** running locally
- **Groq Cloud API Key** ([console.groq.com/keys](https://console.groq.com/keys))

#### Setup
```powershell
git clone https://github.com/rohith871/dhvaniwork.git
cd dhvaniwork

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt

Copy-Item .env.example .env
```

Edit `.env` with your local PostgreSQL connection string and Groq API key:
```ini
DATABASE_URL=postgresql://postgres:YOUR_PASSWORD@localhost:5432/dhvaniwork
DEFAULT_MAX_TRAVEL_RADIUS_KM=15
TOP_K_JOBS=3
MAX_STATE_RETRIES=2
GROQ_API_KEY=gsk_your_groq_api_key_here
GROQ_MODEL=llama-3.3-70b-versatile
```

Initialize the PostgreSQL schema (also verified idempotently on FastAPI startup):
```powershell
Get-Content backend/sql/schema.sql | psql -U postgres -d dhvaniwork
```

Start the FastAPI backend and static UI server in separate terminals:
```powershell
# Terminal 1 — Backend API
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Demo UI
.\.venv\Scripts\python.exe -m http.server 3000 --directory demo-ui
```

Open `http://localhost:3000` in Chrome/Edge (microphone access requires `localhost` or `https://`).

---

## 6. API Reference

Interactive OpenAPI docs are available at `/docs` on the backend.

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Health check returning `{"status": "ok", "project": "DhvaniWork"}`. |
| `POST` | `/voice/transcribe` | Multipart audio upload transcribed via Groq `whisper-large-v3-turbo`. |
| `GET` | `/voice/tts` | Streams neural MP3 audio via `edge-tts` (`en`, `hi`, `te`, `ml`). |
| `POST` | `/sim/turn` | Advances the persistent PostgreSQL call session (`worker` or `owner`) and returns localized `reply_text`, `slots`, and `event`. |
| `GET` | `/jobs/top-k` | Ranked open jobs matching `state`, `district`, `area`, `skill`, `min_wage`, `allow_cross_state`, excluding hidden employers. |
| `POST` | `/applications/{id}/hire` | Owner hire/reject decision with `FOR UPDATE` seat locking and SMS logging. |
| `POST` | `/attendance` | Records worker voice/sim check-in. |
| `POST` | `/payments/confirm` | Dual-sided UPI payment confirmation, dispute creation, and `work_history` update. |
| `POST` | `/complaints` | Files a worker complaint (`not_paid`, `fee_demanded`, `other`) and checks auto-hide threshold. |
| `GET` | `/admin/stats` | Live telemetry feed: counts, jobs, applications, disputes, complaints, SMS logs, and worker earnings ledger. |

---

## 7. Running Offline Tests

Both the backend state machine and the UI call engine have zero-dependency offline test suites:

```powershell
# Backend dialogue, booking, SMS, and complaint tests (73 assertions)
.\.venv\Scripts\python.exe backend/tests/test_flow_offline.py

# UI call engine, greeting barge-in, silence re-ask, and '0' complaint tests (7 assertions)
node demo-ui/tests/call_engine_sim.js
```

---

## 8. Scope & Honest Notes

- **Zero Paid SDKs:** Powered by PostgreSQL, FastAPI, Groq Free Tier (`whisper-large-v3-turbo` + `llama-3.3-70b-versatile`), Microsoft `edge-tts`, and browser Web Audio / MediaRecorder APIs.
- **Simulated Telephony & SMS:** Voice calls run via the browser microphone in the Dual-Phone Simulator, and SMS notifications are persisted in PostgreSQL (`sms_logs`) and displayed live in the UI drawer. Connecting a real PSTN/SMS gateway (e.g., Twilio, Exotel, MSG91) plugs directly into the existing `/sim/turn` and `sms_logs` hooks.

---

## 9. License

Distributed under the **MIT License**.
