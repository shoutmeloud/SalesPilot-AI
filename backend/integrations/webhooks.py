"""
webhooks.py — Inbound webhook handlers for Zoom, Fathom, GoHighLevel
Each handler normalizes the platform payload into a standard CallIngestion dict.
"""

import hashlib
import hmac
import logging
from typing import Optional
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


class CallIngestion:
    """Normalized call data from any source platform."""
    def __init__(
        self,
        source: str,
        rep_name: str,
        prospect_name: str,
        call_date: str,
        duration_seconds: int,
        transcript: Optional[str],
        recording_url: Optional[str],
        external_id: str,
        raw_payload: dict,
    ):
        self.source = source
        self.rep_name = rep_name
        self.prospect_name = prospect_name
        self.call_date = call_date
        self.duration_seconds = duration_seconds
        self.transcript = transcript
        self.recording_url = recording_url
        self.external_id = external_id
        self.raw_payload = raw_payload

    def to_dict(self) -> dict:
        return self.__dict__


# ─── Zoom ────────────────────────────────────────────────────────────────────

def parse_zoom_webhook(payload: dict, secret: str = "") -> Optional[CallIngestion]:
    """
    Handle Zoom Recording Completed webhook.
    Extracts meeting info and recording download URL.

    Docs: https://developers.zoom.us/docs/api/rest/webhook-reference/
    """
    event = payload.get("event")
    if event not in ("recording.completed", "recording.transcript_completed"):
        logger.debug(f"Skipping Zoom event: {event}")
        return None

    obj = payload.get("payload", {}).get("object", {})
    host = obj.get("host_email", "Unknown Rep")
    rep_name = obj.get("host_id", host)

    # Extract participant name as prospect
    participants = obj.get("participant_video", [])
    prospect = participants[0].get("name", "Prospect") if participants else "Prospect"

    # Find transcript or recording URL
    recordings = obj.get("recording_files", [])
    transcript_url = None
    recording_url  = None

    for rec in recordings:
        ftype = rec.get("file_type", "").upper()
        if ftype == "TRANSCRIPT":
            transcript_url = rec.get("download_url")
        elif ftype == "MP4":
            recording_url = rec.get("download_url")

    start_time = obj.get("start_time", datetime.now(timezone.utc).isoformat())
    duration   = obj.get("duration", 0) * 60  # Zoom provides minutes

    return CallIngestion(
        source="zoom",
        rep_name=host,
        prospect_name=prospect,
        call_date=start_time[:10],
        duration_seconds=duration,
        transcript=None,               # Fetched async via transcript_url
        recording_url=recording_url or transcript_url,
        external_id=obj.get("uuid", obj.get("id", "")),
        raw_payload=payload,
    )


def verify_zoom_signature(payload_str: str, signature: str, timestamp: str, secret: str) -> bool:
    """Verify Zoom webhook signature."""
    message = f"v0:{timestamp}:{payload_str}"
    expected = "v0=" + hmac.new(
        secret.encode(), message.encode(), hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


# ─── Fathom ──────────────────────────────────────────────────────────────────

def parse_fathom_webhook(payload: dict) -> Optional[CallIngestion]:
    """
    Handle Fathom call.completed webhook.
    Fathom provides a ready transcript — no audio download needed.

    Docs: https://fathom.video/docs/webhooks
    """
    event = payload.get("event_type")
    if event != "call.completed":
        logger.debug(f"Skipping Fathom event: {event}")
        return None

    data = payload.get("data", {})
    transcript_parts = data.get("transcript", [])

    # Reconstruct full transcript from segments
    full_transcript = "\n\n".join([
        f"[{seg.get('speaker', 'Speaker')}]: {seg.get('text', '')}"
        for seg in transcript_parts
        if seg.get("text")
    ])

    # Extract rep and prospect from attendees
    attendees = data.get("attendees", [])
    host = next((a for a in attendees if a.get("is_host")), None)
    guest = next((a for a in attendees if not a.get("is_host")), None)

    rep_name      = host["name"] if host else "Unknown Rep"
    prospect_name = guest["name"] if guest else "Prospect"

    return CallIngestion(
        source="fathom",
        rep_name=rep_name,
        prospect_name=prospect_name,
        call_date=data.get("started_at", "")[:10],
        duration_seconds=data.get("duration_seconds", 0),
        transcript=full_transcript or None,
        recording_url=data.get("recording_url"),
        external_id=data.get("id", ""),
        raw_payload=payload,
    )


# ─── GoHighLevel ─────────────────────────────────────────────────────────────

def parse_ghl_webhook(payload: dict) -> Optional[CallIngestion]:
    """
    Handle GoHighLevel call_recording webhook.
    GHL sends recordings from its dialer — we extract the audio URL.

    Docs: https://highlevel.stoplight.io/docs/integrations/
    """
    event_type = payload.get("type")
    if event_type not in ("CALL_RECORDING", "call.recording.completed"):
        logger.debug(f"Skipping GHL event: {event_type}")
        return None

    contact = payload.get("contact", {})
    user    = payload.get("user", {})

    rep_name      = user.get("name", "Unknown Rep")
    prospect_name = contact.get("name", "Prospect")

    date_raw = payload.get("dateAdded", datetime.now(timezone.utc).isoformat())
    call_date = date_raw[:10]

    return CallIngestion(
        source="ghl",
        rep_name=rep_name,
        prospect_name=prospect_name,
        call_date=call_date,
        duration_seconds=int(payload.get("duration", 0)),
        transcript=None,
        recording_url=payload.get("recordingUrl") or payload.get("url"),
        external_id=payload.get("id", ""),
        raw_payload=payload,
    )


# ─── Generic Normalizer ───────────────────────────────────────────────────────

def normalize_webhook(source: str, payload: dict, secret: str = "") -> Optional[CallIngestion]:
    """Route to the correct platform parser."""
    parsers = {
        "zoom":   lambda p: parse_zoom_webhook(p, secret),
        "fathom": parse_fathom_webhook,
        "ghl":    parse_ghl_webhook,
    }
    parser = parsers.get(source.lower())
    if not parser:
        raise ValueError(f"Unknown webhook source: {source}. Supported: zoom, fathom, ghl")
    return parser(payload)
