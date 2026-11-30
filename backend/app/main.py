from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
from app.db import get_db_connection
from app.routers import admin, jobs, sim, voice

app = FastAPI(title="DhvaniWork API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)



@app.on_event("startup")
def ensure_schema():
    """Idempotent upgrade: creates the complaints table on databases made before it existed."""
    try:
        ddl = (Path(__file__).resolve().parents[1] / "sql" / "schema.sql").read_text()
        with get_db_connection() as conn:
            conn.execute(ddl)
    except Exception as e:  # never block startup
        print(f"schema check skipped: {e}")


app.include_router(sim.router)
app.include_router(jobs.router)
app.include_router(admin.router)
app.include_router(voice.router)


@app.get("/health")
def health_check():
    return {"status": "ok", "project": "DhvaniWork"}
