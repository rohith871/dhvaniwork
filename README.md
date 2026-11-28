# DhvaniWork (ध्वनिवर्क)
### Voice-First Operational Work & Fintech Engine for India's Blue-Collar Workforce
**Built for the Scaler × Wispr Flow Hackathon**

[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=flat&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15+-4169E1?style=flat&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Groq Cloud](https://img.shields.io/badge/Groq-Whisper_%26_Llama_3.3-F55036?style=flat)](https://groq.com/)
[![Edge-TTS](https://img.shields.io/badge/Edge--TTS-Neural_Voices-0078D7?style=flat)](https://github.com/rany2/edge-tts)
[![Zero Paid SDKs](https://img.shields.io/badge/Cost-%E2%82%B90_Free_/_Open_Source-10B981?style=flat)](#free-resource--hackathon-notes)

---

## 1. Project Overview & Problem Statement

Across India, over 400 million daily-wage workers (*"coolies"*, shramiks, masons, loaders, painters, and helpers) depend on informal morning labor chowks (nakas) to find work. They face three systemic barriers:
1. **Digital Literacy & Script Exclusion:** Existing job portals rely on complex text forms, smartphone apps, and English-centric UIs, excluding workers who cannot read or write.
2. **Uncertainty & Overbooking:** Workers travel long distances only to find that all seats have been filled or the job location is mismatched.
3. **Delayed & Disputed Wages:** Cash settlements often lead to underpayment, non-payment, and disputes with no verifiable audit trail or financial credit history.

**DhvaniWork** bridges this gap through an **ambient, voice-first operational engine**:
- **Bhasha-First Voice Calls:** Both workers and job owners interact through natural voice in **Hindi (हिन्दी)**, **Telugu (తెలుగు)**, **Malayalam (മലയാളം)**, and **English**, over low-latency speech pipelines.
- **Deterministic State Guardrails:** All dialogue is governed by a persistent, deterministic state machine backed by PostgreSQL, preventing LLM hallucinations, duplicate bookings, or off-script stalls.
- **Seat-Locked Hiring & Boundary Guard:** Real-time seat counters guarantee that workers are only dispatched to jobs with verified open seats, with built-in same-state protections (`allow_cross_state=False`) to safeguard local labor pools.
- **Two-Sided Verified Payouts:** Voice attendance check-in, dual-confirmed UPI settlements, dispute escalation rails, and an immutable worker earning history ledger.

---

## 2. End-to-End Pipeline & Core Guardrails

```
[ Worker / Recruiter Voice ]
            │
            ▼
┌───────────────────────────┐
│ Browser Audio Recording   │  navigator.mediaDevices.getUserMedia + MediaRecorder
│ (Real-time VAD Silence)   │  RMS volume threshold with ~1.2s silence detection
└───────────┬───────────────┘
            │ audio/webm (multipart)
            ▼
┌───────────────────────────┐
│ POST /voice/transcribe    │  Groq Whisper (whisper-large-v3-turbo)
│ (Multilingual ASR)        │  Omitted language hint on GREETING for auto-detect
└───────────┬───────────────┘
            │ transcript text
            ▼
┌───────────────────────────┐
│ POST /sim/turn            │  Persistent call_sessions table (PostgreSQL)
│ Deterministic State Rail  │  Worker: GREETING -> ASK_NAME -> ASK_SKILL -> ... -> APPLIED_END
│                           │  Owner:  GREETING -> ASK_WORK_TYPE -> ... -> POSTED_END
└───────────┬───────────────┘
            │
            ├──► Groq NLU (llama-3.3-70b-versatile) structured slot parsing
            │    (with deterministic regex/dictionary fallback if offline)
            │
            ├──► Geographic Top-K Matcher (matcher.py)
            │    Enforces allow_cross_state=False and open_seats > 0
            │
            ▼
┌───────────────────────────┐
│ GET /voice/tts            │  Microsoft Edge Neural Voices (edge-tts)
│ Neural Speech Streaming   │  hi-IN-SwaraNeural, te-IN-ShrutiNeural,
│                           │  ml-IN-SobhanaNeural, en-IN-NeerjaNeural
└───────────┬───────────────┘
            │ audio/mpeg stream
            ▼
[ Tactile Audio Playback & Re-Arming ]
            │ (Mic automatically muted during TTS to eliminate self-triggering)
            ▼
┌────────────────────────────────────────────────────────────────────────┐
│ Verified Operational Lifecycle:                                        │
│ 1. Job Seeding -> 2. Voice Apply -> 3. Lock Seat (Hire) ->             │
│ 4. Voice Attendance Check-in -> 5. Dual UPI Settlement -> 6. Ledger   │
└────────────────────────────────────────────────────────────────────────┘
```

### Core Guardrails Grounded in Code

| Guardrail | Implementation | Behavior |
| :--- | :--- | :--- |
| **Zero-Seat Lock** | `backend/app/services/state_machine.py` (`CONFIRM_APPLY`) | If all seats are occupied (`seats_filled >= seats_total`), booking is blocked and a localized message is returned in the caller's chosen language. |
| **Local Boundary Guard** | `backend/app/services/matcher.py` & `jobs.py` | Out-of-state matches (e.g. West Bengal worker applying for Kerala job) are filtered by default (`allow_cross_state=False`) to protect local labor markets. |
| **State Machine Bounds** | `backend/app/config.py` (`MAX_STATE_RETRIES=2`) | Unrecognized inputs trigger contextual reprompts up to retry caps without getting stuck in infinite loops. |
| **Two-Phase Concurrency** | `backend/app/routers/jobs.py` (`FOR UPDATE` locking) | Database row locking prevents race conditions when multiple workers apply for the last remaining seat. |
| **Self-Trigger Protection** | `demo-ui/app.js` (`playSpokenVoice` / `stopListening`) | Microphone is strictly aborted and muted while TTS audio is playing, then automatically re-arms listening once playback ends. |

---

## 3. Repository Folder Structure

```
dhvaniwork/
│
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── config.py              # Environment settings (Pydantic / python-dotenv)
│   │   ├── db.py                  # psycopg connection pool and database context manager
│   │   ├── main.py                # FastAPI entry point, CORS middleware, router mounts
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   └── schemas.py         # Pydantic models for turns, hiring, attendance, payments
│   │   ├── routers/
│   │   │   ├── admin.py           # GET /admin/stats (live telemetry, ledger, KPI feeds)
│   │   │   ├── jobs.py            # /jobs/top-k, /applications/{id}/hire, /attendance, /payments/confirm
│   │   │   ├── sim.py             # POST /sim/turn (state machine turn processor & SMS logs)
│   │   │   └── voice.py           # GET /voice/tts (Edge-TTS) & POST /voice/transcribe (Groq Whisper)
│   │   └── services/
│   │       ├── matcher.py         # Locality-aware search with district, wage & seat filters
│   │       ├── state_machine.py   # Multi-turn deterministic dialogue engine across 4 languages
│   │       └── voice.py           # Groq Whisper ASR, Groq Llama 3.3 NLU, Edge-TTS audio
│   ├── sql/
│   │   └── schema.sql             # Complete PostgreSQL DDL (users, jobs, sessions, payments)
│   └── requirements.txt           # Verified, pinned Python dependencies
│
├── demo-ui/
│   ├── app.js                     # Phone dialer, Web Audio visualizer, MediaRecorder VAD, telemetry
│   ├── index.html                 # Dual phone simulator (Worker + Owner), live telemetry drawer
│   └── styles.css                 # Bhasha-Tech dark-mode theme, glassmorphic HUD styling
│
├── .env.example                   # Sample environment variable template
├── .gitignore                     # Strictly ignores .env, .venv, pgdata, and local logs
└── README.md                      # Project documentation and judge guide
```

---

## 4. Prerequisites & Setup Commands (Windows PowerShell)

### Prerequisites
- **Python 3.11+** installed (`python --version`)
- **PostgreSQL 14+** (Local installation or free [Supabase](https://supabase.com/) project)
- Free **Groq Cloud API Key** from [console.groq.com/keys](https://console.groq.com/keys)

---

### Step 1: Clone the Repository
```powershell
git clone https://github.com/rohith871/dhvaniwork.git
cd dhvaniwork
```

### Step 2: Create and Activate Virtual Environment
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### Step 3: Install Dependencies
```powershell
pip install -r backend/requirements.txt
```

### Step 4: Configure Environment Variables
Create your local `.env` file from `.env.example`:
```powershell
Copy-Item .env.example .env
```
Open `.env` and fill in your database credentials and Groq API key:
```ini
DATABASE_URL=postgresql://postgres:[YOUR_PASSWORD]@localhost:5432/dhvaniwork
DEFAULT_MAX_TRAVEL_RADIUS_KM=15
TOP_K_JOBS=3
MAX_STATE_RETRIES=2
GROQ_API_KEY=gsk_your_groq_api_key_here
GROQ_MODEL=llama-3.3-70b-versatile
```

### Step 5: Initialize the Database Schema
Execute the SQL schema on your PostgreSQL instance:
```powershell
Get-Content backend/sql/schema.sql | psql -U postgres -d dhvaniwork
```
*(Or paste the contents of `backend/sql/schema.sql` into the Supabase SQL Editor).*

### Step 6: Start the FastAPI Backend
```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```
The backend will be live at `http://127.0.0.1:8000`. You can verify health at `http://127.0.0.1:8000/health`.

### Step 7: Launch the Demo UI
In a second PowerShell terminal:
```powershell
.\.venv\Scripts\python.exe -m http.server 3000 --directory demo-ui
```
Open your browser and navigate to:
```
http://localhost:3000/index.html
```

---

## 5. API Endpoints Reference

All routes are fully operational and documented via FastAPI's interactive Swagger UI at `http://localhost:8000/docs`:

### Voice Pipeline Routes
| Method | Endpoint | Query / Form Params | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/voice/transcribe` | `file` (UploadFile), `language` (optional string) | Transcribes audio bytes using Groq Whisper (`whisper-large-v3-turbo`). |
| `GET` | `/voice/tts` | `text` (string), `lang` (`en`, `hi`, `te`, `ml`) | Streams neural MP3 audio generated via Microsoft Edge Neural TTS. |

### Operational State Machine & Jobs Routes
| Method | Endpoint | Request Body | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | *None* | Returns `{"status": "ok", "project": "DhvaniWork"}`. |
| `POST` | `/sim/turn` | `{"session_id", "phone", "role", "transcript", "language_hint"}` | Processes conversational turn, extracts slots via Groq NLU, updates DB session, and returns localized prompt. |
| `GET` | `/jobs/top-k` | `state`, `district`, `skill`, `min_wage`, `allow_cross_state` | Returns ranked job matches with open seats (`seats_total - seats_filled`). |
| `POST` | `/applications/{id}/hire` | `{"decision": true/false}` | Locks seat (`seats_filled += 1`), marks application hired, and dispatches SMS telemetry. |
| `POST` | `/attendance` | `{"application_id": "...", "method": "voice"}` | Logs worker voice attendance check-in. |
| `POST` | `/payments/confirm` | `{"application_id", "role", "confirmed", "dispute_reason"}` | Dual-sided confirmation for UPI settlement (`amount`), dispute creation, and `work_history` update. |
| `GET` | `/admin/stats` | *None* | Live operational dashboard telemetry (KPIs, active jobs, applications, disputes, SMS logs, worker ledger). |

---

## 6. Live Hackathon Demo Walkthrough (60-Second Flow)

The Demo UI includes **1-Click Judge Presets** located on the top command bar to run a seamless, non-blocking operational walkthrough:

```
[1. Seed Kochi Job] ──► [2. Place Voice Call] ──► [3. Hire & Lock Seat] ──► [4. Attend & Pay] ──► [5. Cross-State Block]
```

1. **Preset 1 (`Seed Kochi Job`):**
   - The Employer phone places a simulated job posting call in English.
   - Posts a **3-Seat Masonry Construction Job** in **Aluva, Ernakulam, Kerala** at **₹900/day**.
   - Telemetry drawer logs the job and dispatches owner confirmation SMS.

2. **Preset 2 (`Place Voice Call`):**
   - Worker phone transitions to the active call screen (`1800-DHVANI Helpline`).
   - Speaks/selects **Malayalam** (or **Telugu** / **Hindi**), provides worker details via voice, and searches nearby jobs.
   - Displays real-time matching cards with **Open Seats Badges** and submits the application.

3. **Preset 3 (`Hire & Lock Seat`):**
   - Employer receives incoming applicant card for **Ramesh Kumar**.
   - Employer clicks **Hire (Locks Seat)**.
   - `seats_filled` increments to `1/3`, seat is locked, and SMS notification fires.

4. **Preset 4 (`Attend & Pay`):**
   - Worker marks voice attendance check-in.
   - Employer initiates dual-confirmed UPI payment of **₹900**.
   - Worker confirms receipt; payout is recorded in the **Worker Ledger** (`₹1,800 total earnings`, 2 completed jobs).

5. **Preset 5 (`Cross-State Boundary Guard`):**
   - Worker from **West Bengal** searches for jobs in Kerala.
   - The engine triggers the **Boundary Guard**:
     > *"Local Boundary Guard Active: Cross-state application blocked to protect local jobs."*
   - Demonstrates responsible AI governance protecting local informal economies.

---

## 7. Free-Resource & Hackathon Notes

- **Zero Paid Subscriptions:** Developed exclusively using free-tier and open-source infrastructure:
  - **Groq Cloud Free Tier:** Fast inference for Whisper ASR (`whisper-large-v3-turbo`) and Llama 3.3 NLU (`llama-3.3-70b-versatile`).
  - **Microsoft Edge Neural Voices (`edge-tts`):** High-definition voice synthesis for 4 Indian languages with zero API billing.
  - **PostgreSQL + pgcrypto:** Open-source relational data store with UUID generation and ACID transactional row locking.
  - **Browser Web Speech API & MediaRecorder:** Native browser voice capture requiring zero external client libraries.
- **Fail-Safe Fallbacks:** If the microphone is disabled, users can seamlessly switch to tactile choice triggers or text input without stalling the conversation.
- **Privacy & Security:** Sensitive credentials (`.env`) are strictly excluded via `.gitignore`. No worker PII is exposed to third-party ad networks.

---

## 8. License

Distributed under the **MIT License**. Built with pride for Indian workers at the **Scaler × Wispr Flow Hackathon**.
