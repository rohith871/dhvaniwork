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
        "You are the NLU engine for DhvaniWork, an Indian voice job platform.\n"
        f"Role: {role}. State: {state}. Language: {language}.\n"
        "Extract the slot value for the current state and reply naturally in the caller's language.\n"
        "States: ASK_NAME=full name, ASK_SKILL=work type, ASK_STATE=Indian state, "
        "ASK_DISTRICT=district, ASK_AREA=locality, ASK_DATE=date, ASK_TIME=start time HH:MM AM/PM, "
        "ASK_WAGE=integer rupees, ASK_WORK_TYPE=job description, ASK_SEATS_TOTAL=integer seats, "
        "ASK_FOOD=bool, ASK_TRANSPORT=bool, SELECT_JOB=integer 1-3, "
        "CONFIRM_APPLY=bool, CONFIRM_JOB=bool.\n"
        "Respond ONLY with valid JSON:\n"
        '{"extracted_value": <string|int|bool>, "detected_language": <"en"|"hi"|"te"|"ml"|null>, '
        '"natural_reply": <short natural spoken sentence in caller language>}'
    )

    # Pass only relevant filled slots (not the full dict) to keep token count low
    relevant_keys = {"name", "skill", "state", "district", "area", "work_type", "language"}
    slim_slots = {k: v for k, v in slots.items() if k in relevant_keys and v}
    user_message = (
        f"Transcript: \"{transcript}\"\n"
        f"Filled slots: {json.dumps(slim_slots)}"
    )

    try:
        with httpx.Client(timeout=2.5) as client:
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
                    "temperature": 0.1,
                    "max_tokens": 256,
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
    """Synchronous helper for generating edge-tts audio bytes."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop and loop.is_running():
        # Running in existing event loop
        import nest_asyncio  # type: ignore
        nest_asyncio.apply()
        return loop.run_until_complete(generate_edge_tts_audio_async(text, language))
    return asyncio.run(generate_edge_tts_audio_async(text, language))


def transcribe_audio_groq(
    audio_bytes: bytes,
    filename: str = "speech.webm",
    language: str | None = None,
) -> str | None:
    """Transcribe audio using Groq Whisper (whisper-large-v3-turbo)."""
    if not settings.groq_api_key or not audio_bytes:
        logger.warning("Groq Whisper transcription skipped: Missing API key or empty audio bytes")
        return None

    valid_langs = {"en", "hi", "te", "ml"}
    data: dict[str, Any] = {
        "model": "whisper-large-v3-turbo",
        "response_format": "json",
    }
    # Pass language only when set to a valid ISO code; omit on GREETING for multilingual detection
    if language and language.strip().lower() in valid_langs:
        data["language"] = language.strip().lower()

    content_type = "audio/webm"
    if filename.endswith(".wav"):
        content_type = "audio/wav"
    elif filename.endswith(".mp3"):
        content_type = "audio/mpeg"
    elif filename.endswith(".ogg") or filename.endswith(".opus"):
        content_type = "audio/ogg"

    files = {
        "file": (filename, audio_bytes, content_type),
    }

    try:
        with httpx.Client(timeout=7.0) as client:
            resp = client.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {settings.groq_api_key}"},
                files=files,
                data=data,
            )
            if resp.status_code != 200:
                logger.warning(f"Groq Whisper returned HTTP {resp.status_code}: {resp.text}")
                return None

            res_json = resp.json()
            text = (res_json.get("text") or "").strip()
            logger.info(f"Groq Whisper transcribed {len(audio_bytes)} bytes -> '{text}'")
            return text if text else None
    except Exception as e:
        logger.warning(f"Groq Whisper transcription error: {e}")
        return None
