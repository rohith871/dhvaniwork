import logging
from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile
from app.services.voice import generate_edge_tts_audio_async, transcribe_audio_groq

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/voice", tags=["voice"])


@router.get("/tts")
async def text_to_speech(
    text: str = Query(..., min_length=1, max_length=1000),
    lang: str = Query("en", pattern="^(en|hi|te|ml)$"),
):
    """Generate spoken neural voice MP3 audio using edge-tts."""
    try:
        audio_bytes = await generate_edge_tts_audio_async(text, language=lang)
        if not audio_bytes:
            raise HTTPException(status_code=500, detail="Failed to synthesize audio")
        return Response(
            content=audio_bytes,
            media_type="audio/mpeg",
            headers={"Content-Disposition": "inline; filename=speech.mp3"},
        )
    except Exception as e:
        logger.error(f"TTS generation error: {e}")
        raise HTTPException(status_code=500, detail=f"TTS synthesis error: {e}")


@router.post("/transcribe")
async def transcribe_audio(
    file: UploadFile = File(...),
    language: str | None = Form(None),
):
    """Transcribe voice audio using Groq Whisper (whisper-large-v3-turbo)."""
    try:
        content = await file.read()
        if not content:
            raise HTTPException(status_code=422, detail="Empty audio payload")

        filename = file.filename or "speech.webm"
        lang_code = (
            language.strip().lower()
            if language and language.strip() and language.strip().lower() != "null"
            else None
        )

        transcript = transcribe_audio_groq(
            content,
            filename=filename,
            language=lang_code,
        )
        if transcript:
            return {"transcript": transcript}

        raise HTTPException(
            status_code=502,
            detail="Transcription failed or Groq Whisper returned empty transcript",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Voice transcription error: {e}")
        raise HTTPException(status_code=500, detail=str(e))
