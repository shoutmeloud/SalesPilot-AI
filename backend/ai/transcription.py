"""
transcription.py — Audio-to-text via OpenAI Whisper API
Supports mp3, mp4, wav, m4a, webm formats.
"""

import logging
import os
import tempfile

from openai import OpenAI
from ..config import settings

logger = logging.getLogger(__name__)

SUPPORTED_FORMATS = {".mp3", ".mp4", ".m4a", ".wav", ".webm", ".ogg", ".mpeg"}
MAX_FILE_SIZE_MB = 25  # Whisper API limit


def transcribe_audio(audio_bytes: bytes, filename: str) -> dict:
    """
    Send audio to OpenAI Whisper and return transcript with metadata.

    Args:
        audio_bytes: Raw audio file bytes
        filename: Original filename (used to detect format)

    Returns:
        dict with text, duration estimate, language
    """
    ext = os.path.splitext(filename)[1].lower()
    if ext not in SUPPORTED_FORMATS:
        raise ValueError(f"Unsupported audio format: {ext}. Supported: {', '.join(SUPPORTED_FORMATS)}")

    size_mb = len(audio_bytes) / (1024 * 1024)
    if size_mb > MAX_FILE_SIZE_MB:
        raise ValueError(f"File too large ({size_mb:.1f} MB). Max size: {MAX_FILE_SIZE_MB} MB")

    client = OpenAI(api_key=settings.openai_api_key)

    # Write to temp file (Whisper API requires a file-like object with a name)
    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
        tmp.write(audio_bytes)
        tmp_path = tmp.name

    try:
        logger.info(f"Transcribing {filename} ({size_mb:.1f} MB) ...")
        with open(tmp_path, "rb") as f:
            response = client.audio.transcriptions.create(
                model=settings.whisper_model,
                file=f,
                response_format="verbose_json",   # Includes segments + duration
                timestamp_granularities=["segment"],
            )

        transcript = response.text.strip()
        duration = getattr(response, "duration", None)

        logger.info(f"Transcription complete — {len(transcript)} characters")
        return {
            "transcript": transcript,
            "duration_seconds": int(duration) if duration else estimate_duration_from_text(transcript),
            "language": getattr(response, "language", "en"),
            "segments": _extract_segments(response),
        }

    finally:
        os.unlink(tmp_path)


def _extract_segments(response) -> list[dict]:
    """Pull timestamp segments from Whisper verbose_json response."""
    segments = getattr(response, "segments", []) or []
    return [
        {
            "start": round(s.get("start", 0), 1),
            "end": round(s.get("end", 0), 1),
            "text": s.get("text", "").strip(),
        }
        for s in segments
    ]


def estimate_duration_from_text(transcript: str) -> int:
    """Fallback: estimate call duration from word count (~130 wpm average)."""
    word_count = len(transcript.split())
    return int((word_count / 130) * 60)


def format_transcript_with_speakers(transcript: str, rep_name: str) -> str:
    """
    Attempt to annotate transcript with speaker labels.
    Uses simple heuristics — for production use a diarization model (e.g. pyannote).
    """
    # Basic: alternate paragraphs between Rep and Prospect
    paragraphs = [p.strip() for p in transcript.split("\n\n") if p.strip()]
    labeled = []
    for i, para in enumerate(paragraphs):
        speaker = rep_name if i % 2 == 0 else "Prospect"
        labeled.append(f"[{speaker}]: {para}")
    return "\n\n".join(labeled) if labeled else transcript
