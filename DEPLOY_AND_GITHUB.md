# DhvaniWork: deploy + GitHub, step by step

## 0. Apply this update
1. Unzip this folder.
2. Copy `backend/` and `demo-ui/` OVER your existing project (say "replace" when asked).
3. Do not delete your own files: app/db.py, app/config.py, app/routers/sim.py, app/routers/voice.py, Dockerfile, docker-compose.yml, .env.

## 1. Run it locally in Docker first
    docker compose up --build
Open http://localhost:8000/health -> should show {"status":"ok","project":"DhvaniWork"}.
Open demo-ui/index.html in Chrome (mic needs https or localhost), click call, say "Telugu".
If something fails, run `docker compose logs backend` and send me the last 30 lines.

## 2. Deploy (simple path: Render)
1. Push your project to GitHub (section 3).
2. render.com -> New -> PostgreSQL (free). Copy its "Internal Database URL".
3. render.com -> New -> Web Service -> pick your repo -> Runtime: Docker (it uses your Dockerfile).
4. Environment variables: your DB URL variable (same name your app/config.py reads), GROQ_API_KEY, and any others in your .env.
5. Deploy. Open https://YOUR-APP.onrender.com/health.
6. The tables are created automatically on startup (main.py runs sql/schema.sql).
7. In demo-ui, set the API address to your https://YOUR-APP.onrender.com URL, host the demo-ui folder on Netlify (drag and drop) or GitHub Pages.

## 3. Contribute to the GitHub repo (rohith871/dhvaniwork)
Install Git first (git-scm.com). Then in a terminal:

If you are NOT a collaborator on that repo (normal case):
1. Open github.com/rohith871/dhvaniwork -> click Fork (top right).
2. `git clone https://github.com/YOUR-USERNAME/dhvaniwork.git`
3. `cd dhvaniwork`
4. `git checkout -b voice-language-and-sms-fixes`
5. Copy the updated backend/ and demo-ui/ into this folder (replace files).
6. `git status` (see what changed), then `git add .`
7. `git commit -m "Voice language selection, employer SMS, complaint on 0"`
8. `git push -u origin voice-language-and-sms-fixes`
9. On GitHub click "Compare & pull request" -> write what changed -> Create pull request.
If you ARE a collaborator, skip the Fork and clone the original URL directly; steps 4-9 are the same.

NEVER commit your .env or API keys. Check `.gitignore` contains `.env`.

## Honest limits
- "SMS" is saved in the sms_logs table. No real SMS provider (Twilio, MSG91...) is connected yet.
- The call is a browser microphone simulation. A real phone number needs a telephony provider (Twilio, Exotel...) connected to the same backend.
