# What changed (this update)

Files changed vs your dhvani-update.zip:
- backend/app/services/state_machine.py  (language detection, answer validation, employer SMS, complaint on 0)
- backend/app/services/native_prompts.py (all fixed messages + SMS texts in en/hi/te/ml)
- demo-ui/index.html                      (caller can cut in during greeting, silence re-asks, 0 = complaint)
- NEW backend/tests/test_flow_offline.py + fake_db.py, demo-ui/tests/call_engine_sim.js

Nothing else needs changing. No new dependencies. No schema change (the complaints table is already in schema.sql).

Run the offline checks:
    python backend/tests/test_flow_offline.py
    node demo-ui/tests/call_engine_sim.js

## Review pass (v3)
- Re-checked every bug from the chat against the code: voice language pick (Telugu/Telagu/తెలుగు/script-only), agent no longer cycles
  through languages after the caller answers, next question only after a valid answer, employer SMS, 0 = complaint. All OK.
- Fix: if the caller names two languages ("Hindi or Telugu") the FIRST one said now wins (was: always Telugu).
- Tests: 73/73 (backend) and 7/7 (call engine) pass.

NOTE: this zip is an OVERLAY. Copy it over your project; do NOT delete your own app/db.py, app/config.py,
app/routers/sim.py, app/routers/voice.py, Dockerfile, docker-compose.yml, .env — they are not in this zip.
