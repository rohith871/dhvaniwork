import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    database_url: str = os.getenv("DATABASE_URL", "")
    default_max_travel_radius_km: int = int(os.getenv("DEFAULT_MAX_TRAVEL_RADIUS_KM", "15"))
    top_k_jobs: int = int(os.getenv("TOP_K_JOBS", "3"))
    max_state_retries: int = int(os.getenv("MAX_STATE_RETRIES", "2"))
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    groq_model: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")


settings = Settings()
