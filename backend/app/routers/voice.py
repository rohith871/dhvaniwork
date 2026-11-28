import logging
from fastapi import APIRouter, File, HTTPException, Query, Response, UploadFile
from app.services.voice import generate_edge_tts_audio_async, transcribe_audio_whisper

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
async def transcribe_audio(file: UploadFile = File(...)):
    """Transcribe voice audio using local faster-whisper if installed, or report fallback."""
    try:
        content = await file.read()
        transcript = transcribe_audio_whisper(content)
        if transcript:
            return {"transcript": transcript, "fallback": False}
        return {
            "transcript": "",
            "fallback": True,
            "detail": "Use browser SpeechRecognition or text input fallback",
        }
    except Exception as e:
        logger.warning(f"Voice transcription error: {e}")
        return {
            "transcript": "",
            "fallback": True,
            "detail": str(e),
        }
