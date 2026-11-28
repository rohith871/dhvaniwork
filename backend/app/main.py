from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routers import admin, jobs, sim, voice

app = FastAPI(title="DhvaniWork API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(sim.router)
app.include_router(jobs.router)
app.include_router(admin.router)
app.include_router(voice.router)


@app.get("/health")
def health_check():
    return {"status": "ok", "project": "DhvaniWork"}
