import asyncio
import json
import logging
from typing import Any
import httpx
from app.config import settings

logger = logging.getLogger(__name__)

VOICE_MAP = {
    "ml": "ml-IN-SobhanaNeural",
    "hi": "hi-IN-SwaraNeural",
    "te": "te-IN-ShrutiNeural",
    "en": "en-IN-NeerjaNeural",
}


def call_groq_extract_and_reply(
    *,
    role: str,
    state: str,
    language: str,
    transcript: str,
    slots: dict[str, Any],
) -> dict[str, Any] | None:
    """Use Groq LLM to extract structured slot values and produce a natural voice response.

    Returns None on any error, missing key, or rate-limit so the deterministic state
    machine executes its verified fallback.
    """
    if not settings.groq_api_key:
        return None

    system_prompt = (
        "You are the NLU & Voice Dialogue engine for DhvaniWork, an Indian voice-first "
        "work platform connecting daily wage workers ('coolies'/shramiks) with local job owners.\n"
        f"Caller role: {role}. Current conversation state: {state}. Language: {language}.\n"
        "Your task: Extract the slot value for the current state from the transcript and provide a natural spoken response.\n"
        "States mapping:\n"
        "- ASK_NAME: extract full name\n"
        "- ASK_SKILL: extract skill/work type (e.g. construction, loading, painting, helper)\n"
        "- ASK_STATE: extract Indian state (e.g. Kerala, Telangana, Bihar)\n"
        "- ASK_DISTRICT: extract district name\n"
        "- ASK_AREA: extract locality/town\n"
        "- ASK_DATE: extract date (e.g. today, tomorrow, or YYYY-MM-DD)\n"
        "- ASK_TIME: extract start time (e.g. 08:00 AM)\n"
        "- ASK_WAGE: extract minimum integer wage in rupees\n"
        "- ASK_WORK_TYPE: extract job description\n"
        "- ASK_SEATS_TOTAL: extract integer number of worker seats needed\n"
        "- ASK_FOOD: extract boolean true/false\n"
        "- ASK_TRANSPORT: extract boolean true/false\n"
        "- SELECT_JOB: extract integer option number (1, 2, 3)\n"
        "- CONFIRM_APPLY: extract boolean true/false\n"
        "- CONFIRM_JOB: extract boolean true/false\n\n"
        "Respond ONLY with valid JSON in this exact structure:\n"
        "{\n"
        '  "extracted_value": <extracted string, integer, or boolean>,\n'
        '  "detected_language": <"en" | "hi" | "te" | "ml" | null>,\n'
        '  "natural_reply": <short, natural, spoken sentence in caller language>\n'
        "}"
    )

    user_message = (
        f"Transcript: \"{transcript}\"\n"
        f"Known slots so far: {json.dumps(slots)}"
    )

    try:
        with httpx.Client(timeout=4.0) as client:
            resp = client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.groq_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": settings.groq_model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_message},
                    ],
                    "temperature": 0.2,
                    "response_format": {"type": "json_object"},
                },
            )
            if resp.status_code != 200:
                logger.warning(f"Groq API returned HTTP {resp.status_code}")
                return None

            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            return parsed
    except Exception as e:
        logger.warning(f"Groq NLU call failed: {e}")
        return None


async def generate_edge_tts_audio_async(text: str, language: str = "en") -> bytes:
    """Generate high-quality neural voice speech using edge-tts."""
    import edge_tts

    voice = VOICE_MAP.get(language, VOICE_MAP["en"])
    communicate = edge_tts.Communicate(text, voice)
    audio_chunks = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio_chunks.append(chunk["data"])
    return b"".join(audio_chunks)


def generate_edge_tts_audio(text: str, language: str = "en") -> bytes:
    """Synchronous wrapper for generating edge-tts audio bytes."""
    return asyncio.run(generate_edge_tts_audio_async(text, language))


def transcribe_audio_whisper(audio_bytes: bytes) -> str | None:
    """Transcribe audio using faster-whisper if installed locally, else None."""
    try:
        import io
        import tempfile
        from faster_whisper import WhisperModel  # type: ignore

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp.write(audio_bytes)
            tmp_path = tmp.name

        model = WhisperModel("tiny", device="cpu", compute_type="int8")
        segments, _ = model.transcribe(tmp_path)
        text = " ".join(seg.text for seg in segments).strip()
        return text if text else None
    except Exception as e:
        logger.info(f"faster-whisper transcription fallback active: {e}")
        return None
