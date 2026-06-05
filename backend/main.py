"""
main.py — SalesPilot AI FastAPI Application
AI-powered sales coaching platform backend.
"""

import logging
import os
import json
import uuid
from datetime import datetime, timezone, timedelta
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

from config import settings
from storage.database import (
    init_db, create_call, get_call, update_call, list_calls,
    get_rep_stats, get_dashboard_stats, get_leaderboard, get_or_create_rep, list_reps
)
from ai.transcription import transcribe_audio
from ai.scoring import analyze_call
from ai.coaching import generate_coaching_message, send_to_slack
from integrations.webhooks import normalize_webhook

logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


# ─── Lifespan ─────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    os.makedirs(settings.upload_dir, exist_ok=True)
    logger.info("🚀 SalesPilot AI started")
    yield


# ─── App ──────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="SalesPilot AI",
    description="AI-powered sales coaching — automatic call scoring, objection analysis, and performance tracking.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins.split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─── Schemas ──────────────────────────────────────────────────────────────────

class TranscriptSubmission(BaseModel):
    rep_name: str
    transcript: str
    prospect_name: Optional[str] = ""
    call_date: Optional[str] = ""
    duration_seconds: Optional[int] = 0
    notes: Optional[str] = ""

class WebhookPayload(BaseModel):
    source: str    # zoom | fathom | ghl
    payload: dict

class SlackSendRequest(BaseModel):
    call_id: str

class RepCreate(BaseModel):
    name: str
    email: Optional[str] = ""
    slack_user_id: Optional[str] = ""


# ─── Background: Full Analysis Pipeline ──────────────────────────────────────

def run_full_analysis(call_id: str):
    """
    Background task: transcribe (if audio) → score → generate coaching → (optionally) Slack.
    Runs synchronously in a thread pool via FastAPI BackgroundTasks.
    """
    import asyncio

    call = get_call(call_id)
    if not call:
        logger.error(f"Call {call_id} not found for analysis")
        return

    try:
        # Step 1 — Transcription (if audio file uploaded)
        if call.get("audio_filename") and not call.get("transcript"):
            update_call(call_id, status="transcribing")
            audio_path = os.path.join(settings.upload_dir, call["audio_filename"])
            if os.path.exists(audio_path):
                with open(audio_path, "rb") as f:
                    audio_bytes = f.read()
                result = transcribe_audio(audio_bytes, call["audio_filename"])
                update_call(
                    call_id,
                    transcript=result["transcript"],
                    duration_seconds=result.get("duration_seconds", 0),
                )
                call = get_call(call_id)

        # Step 2 — AI Scoring
        transcript = call.get("transcript", "")
        if not transcript:
            update_call(call_id, status="error", notes="No transcript available for analysis")
            return

        update_call(call_id, status="analyzing")
        analysis = analyze_call(transcript, call["rep_name"], call.get("duration_seconds", 0))

        update_call(
            call_id,
            status="complete",
            overall_score=analysis["overall_score"],
            grade=analysis["grade"],
            analysis=analysis,
        )
        call = get_call(call_id)
        logger.info(f"✓ Analysis complete for call {call_id[:8]} — {analysis['overall_score']}/100")

        # Step 3 — Coaching message + Slack (fire-and-forget)
        if settings.slack_webhook_url or settings.slack_bot_token:
            try:
                coaching_msg = generate_coaching_message(analysis, call["rep_name"])
                asyncio.run(send_to_slack(call, analysis, coaching_msg))
                update_call(call_id, slack_sent=1)
            except Exception as e:
                logger.warning(f"Slack delivery failed: {e}")

    except Exception as e:
        logger.error(f"Analysis pipeline error for {call_id}: {e}")
        update_call(call_id, status="error", notes=str(e))


# ─── Routes: Health ───────────────────────────────────────────────────────────

@app.get("/api/health", tags=["System"])
async def health():
    return {"status": "ok", "app": settings.app_name, "version": "1.0.0"}


# ─── Routes: Calls ────────────────────────────────────────────────────────────

@app.post("/api/calls/upload-audio", tags=["Calls"])
async def upload_audio_call(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    rep_name: str = "Unknown Rep",
    prospect_name: str = "",
    call_date: str = "",
    notes: str = "",
):
    """Upload audio file — Whisper transcription + AI scoring runs in background."""
    allowed = {".mp3", ".mp4", ".m4a", ".wav", ".webm"}
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in allowed:
        raise HTTPException(400, f"Unsupported format: {ext}")

    content = await file.read()
    if len(content) > 25 * 1024 * 1024:
        raise HTTPException(413, "File too large (max 25 MB)")

    # Save audio
    filename = f"{uuid.uuid4()}{ext}"
    audio_path = os.path.join(settings.upload_dir, filename)
    with open(audio_path, "wb") as f:
        f.write(content)

    call = create_call(
        rep_name=rep_name,
        call_date=call_date or datetime.now().date().isoformat(),
        source="upload",
        prospect_name=prospect_name,
        audio_filename=filename,
        notes=notes,
    )

    background_tasks.add_task(run_full_analysis, call["id"])
    return {"call_id": call["id"], "status": "processing", "message": "Transcription and analysis running in background"}


@app.post("/api/calls/submit-transcript", tags=["Calls"])
async def submit_transcript(req: TranscriptSubmission, background_tasks: BackgroundTasks):
    """Submit a transcript directly — skips Whisper, runs AI scoring in background."""
    if len(req.transcript.strip()) < 100:
        raise HTTPException(400, "Transcript too short (minimum ~100 characters)")

    call = create_call(
        rep_name=req.rep_name,
        call_date=req.call_date or datetime.now().date().isoformat(),
        source="transcript",
        prospect_name=req.prospect_name,
        duration_seconds=req.duration_seconds,
        transcript=req.transcript,
        notes=req.notes,
    )

    background_tasks.add_task(run_full_analysis, call["id"])
    return {"call_id": call["id"], "status": "analyzing", "message": "AI scoring running in background"}


@app.get("/api/calls", tags=["Calls"])
async def list_all_calls(
    rep_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
):
    """List calls with optional filters."""
    calls = list_calls(rep_id=rep_id, status=status, limit=limit, offset=offset)
    return {"calls": calls, "total": len(calls)}


@app.get("/api/calls/{call_id}", tags=["Calls"])
async def get_call_detail(call_id: str):
    """Get full call details including complete AI analysis."""
    call = get_call(call_id)
    if not call:
        raise HTTPException(404, f"Call {call_id} not found")
    return call


@app.post("/api/calls/{call_id}/reanalyze", tags=["Calls"])
async def reanalyze_call(call_id: str, background_tasks: BackgroundTasks):
    """Re-run AI analysis on an existing call (useful if model improves)."""
    call = get_call(call_id)
    if not call:
        raise HTTPException(404, "Call not found")
    update_call(call_id, status="pending")
    background_tasks.add_task(run_full_analysis, call_id)
    return {"status": "reanalyzing", "call_id": call_id}


# ─── Routes: Slack ────────────────────────────────────────────────────────────

@app.post("/api/calls/{call_id}/send-slack", tags=["Coaching"])
async def send_slack_feedback(call_id: str):
    """Manually trigger Slack delivery of a call review."""
    call = get_call(call_id)
    if not call or not call.get("analysis"):
        raise HTTPException(400, "Call must be fully analyzed before sending to Slack")

    coaching_msg = generate_coaching_message(call["analysis"], call["rep_name"])
    result = await send_to_slack(call, call["analysis"], coaching_msg)
    update_call(call_id, slack_sent=1)
    return {"status": "sent", "result": result}


# ─── Routes: Webhooks ─────────────────────────────────────────────────────────

@app.post("/api/webhooks/{source}", tags=["Integrations"])
async def handle_webhook(source: str, request: Request, background_tasks: BackgroundTasks):
    """
    Receive webhooks from Zoom, Fathom, or GoHighLevel.
    Auto-creates a call record and queues analysis.
    """
    payload = await request.json()

    try:
        ingestion = normalize_webhook(source, payload)
    except ValueError as e:
        raise HTTPException(400, str(e))

    if not ingestion:
        return {"status": "ignored", "reason": "Event type not relevant"}

    call = create_call(
        rep_name=ingestion.rep_name,
        call_date=ingestion.call_date,
        source=ingestion.source,
        prospect_name=ingestion.prospect_name,
        duration_seconds=ingestion.duration_seconds,
        transcript=ingestion.transcript or "",
    )

    background_tasks.add_task(run_full_analysis, call["id"])
    return {"status": "accepted", "call_id": call["id"]}


# ─── Routes: Dashboard & Analytics ───────────────────────────────────────────

@app.get("/api/dashboard/stats", tags=["Dashboard"])
async def dashboard_stats():
    """Aggregate stats for the overview dashboard."""
    return get_dashboard_stats()


@app.get("/api/dashboard/leaderboard", tags=["Dashboard"])
async def leaderboard():
    """Rep leaderboard ranked by average score."""
    return {"leaderboard": get_leaderboard()}


@app.get("/api/reps", tags=["Reps"])
async def list_all_reps():
    return {"reps": list_reps()}


@app.post("/api/reps", tags=["Reps"])
async def create_rep_endpoint(req: RepCreate):
    rep = get_or_create_rep(req.name, req.email or "")
    return rep


@app.get("/api/reps/{rep_id}/scorecard", tags=["Reps"])
async def rep_scorecard(rep_id: str):
    """Full scorecard for one rep: stats + last 10 calls + category averages."""
    stats = get_rep_stats(rep_id)
    calls = list_calls(rep_id=rep_id, status="complete", limit=10)

    # Average category scores across calls
    category_totals: dict[str, list[int]] = {}
    for c in calls:
        analysis = c.get("analysis") or {}
        for cat, data in (analysis.get("categories") or {}).items():
            category_totals.setdefault(cat, []).append(data.get("score", 0))

    category_averages = {
        cat: round(sum(scores) / len(scores), 1)
        for cat, scores in category_totals.items()
        if scores
    }

    return {
        "rep_id": rep_id,
        "stats": stats,
        "category_averages": category_averages,
        "recent_calls": calls,
    }


# ─── Demo Data Seeder ─────────────────────────────────────────────────────────

@app.post("/api/demo/seed", tags=["Demo"])
async def seed_demo_data():
    """
    Seed the database with realistic mock call data.
    Perfect for portfolio demos — no API key needed for this endpoint.
    """
    DEMO_REPS = [
        {"name": "Alex Chen",      "color": "#6366f1"},
        {"name": "Sarah Martinez", "color": "#f97316"},
        {"name": "Marcus Johnson", "color": "#22c55e"},
        {"name": "Priya Patel",    "color": "#3b82f6"},
        {"name": "Tom Williams",   "color": "#ec4899"},
    ]

    DEMO_CALLS = [
        {"rep": "Alex Chen",      "score": 88, "grade": "A-", "prospect": "DataFlow Inc",      "outcome": "demo_booked",    "days_ago": 1,  "duration": 1920},
        {"rep": "Sarah Martinez", "score": 72, "grade": "B",  "prospect": "Vertex Solutions",  "outcome": "follow_up",      "days_ago": 1,  "duration": 2580},
        {"rep": "Marcus Johnson", "score": 91, "grade": "A+", "prospect": "NovaTech Ltd",       "outcome": "won",            "days_ago": 2,  "duration": 3120},
        {"rep": "Priya Patel",    "score": 65, "grade": "B-", "prospect": "GlobalEdge Corp",    "outcome": "no_decision",    "days_ago": 2,  "duration": 1440},
        {"rep": "Tom Williams",   "score": 55, "grade": "C+", "prospect": "BlueRidge Partners", "outcome": "lost",           "days_ago": 3,  "duration": 2040},
        {"rep": "Alex Chen",      "score": 82, "grade": "A-", "prospect": "Pinnacle Group",     "outcome": "proposal_sent",  "days_ago": 4,  "duration": 2700},
        {"rep": "Sarah Martinez", "score": 79, "grade": "B+", "prospect": "CoreLogic Systems",  "outcome": "demo_booked",    "days_ago": 5,  "duration": 2160},
        {"rep": "Marcus Johnson", "score": 86, "grade": "A",  "prospect": "Meridian AI",        "outcome": "proposal_sent",  "days_ago": 6,  "duration": 3360},
        {"rep": "Priya Patel",    "score": 74, "grade": "B",  "prospect": "Cascade Digital",    "outcome": "follow_up",      "days_ago": 7,  "duration": 1980},
        {"rep": "Tom Williams",   "score": 61, "grade": "C+", "prospect": "Summit Analytics",   "outcome": "no_decision",    "days_ago": 8,  "duration": 2400},
        {"rep": "Alex Chen",      "score": 90, "grade": "A+", "prospect": "CloudPeak Corp",     "outcome": "won",            "days_ago": 10, "duration": 2880},
        {"rep": "Sarah Martinez", "score": 68, "grade": "B-", "prospect": "Delta Systems",      "outcome": "lost",           "days_ago": 11, "duration": 1800},
        {"rep": "Marcus Johnson", "score": 77, "grade": "B+", "prospect": "Apex Ventures",      "outcome": "demo_booked",    "days_ago": 12, "duration": 2520},
        {"rep": "Priya Patel",    "score": 83, "grade": "A-", "prospect": "Vector Analytics",   "outcome": "proposal_sent",  "days_ago": 13, "duration": 3060},
        {"rep": "Tom Williams",   "score": 70, "grade": "B",  "prospect": "Horizon Tech",       "outcome": "follow_up",      "days_ago": 14, "duration": 2340},
    ]

    def make_analysis(d: dict) -> dict:
        s = d["score"]
        return {
            "overall_score": s,
            "grade": d["grade"],
            "one_line_summary": f"Call with {d['prospect']} resulted in {d['outcome'].replace('_', ' ')}.",
            "talk_ratio": {"rep_percent": 62, "prospect_percent": 38},
            "categories": {
                "opening":            {"score": min(10, max(1, round(s/10 + 0.5))), "notes": "Good rapport.", "highlights": ["Clear agenda"], "improvements": ["More personalization"]},
                "discovery":          {"score": min(10, max(1, round(s/10 - 0.5))), "notes": "Decent probing.", "highlights": ["Identified pain"], "improvements": ["Dig deeper on budget"]},
                "pitch":              {"score": min(10, max(1, round(s/10))),        "notes": "On-point pitch.", "highlights": ["ROI focus"],       "improvements": ["More social proof"]},
                "objection_handling": {"score": min(10, max(1, round(s/10 - 1))),   "notes": "Some gaps.",     "highlights": ["Stayed calm"],      "improvements": ["Better reframes"]},
                "closing":            {"score": min(10, max(1, round(s/10 + 0.3))), "notes": "Clear ask.",     "highlights": ["Next steps set"],   "improvements": ["Create more urgency"]},
            },
            "objections": [
                {"objection": "We already have a solution", "rep_response": "Acknowledged and pivoted to gaps", "handling_score": 7, "effectiveness": "good", "suggested_response": "What gaps, if any, are you still experiencing?"},
                {"objection": "The price is too high",      "rep_response": "Discussed ROI and value",          "handling_score": 6, "effectiveness": "good", "suggested_response": "Compared to the cost of the problem you described..."},
            ],
            "closing_analysis": {
                "attempted_close": True, "close_type": "trial", "next_steps_set": True,
                "next_steps_detail": "Follow-up scheduled", "call_outcome": d["outcome"],
                "effectiveness_notes": "Reasonable close, could be more direct."
            },
            "strengths": ["Strong product knowledge", "Good active listening", "Professional tone"],
            "coaching_priorities": ["Work on discovery depth", "Improve urgency creation", "Reduce filler words"],
            "sentiment": {"overall": "positive", "prospect_engagement": "medium", "rep_energy": "high"},
            "metrics": {"questions_asked": 7, "objections_raised": 2, "filler_words_detected": 14, "features_mentioned": ["automation", "reporting"]},
        }

    created_calls = 0
    today = datetime.now().date()

    for demo in DEMO_CALLS:
        call_date = (today - timedelta(days=demo["days_ago"])).isoformat()
        call = create_call(
            rep_name=demo["rep"],
            call_date=call_date,
            source="demo",
            prospect_name=demo["prospect"],
            duration_seconds=demo["duration"],
            transcript=f"[Demo transcript for {demo['rep']} with {demo['prospect']}]",
        )
        analysis = make_analysis(demo)
        update_call(
            call["id"],
            status="complete",
            overall_score=demo["score"],
            grade=demo["grade"],
            analysis=analysis,
        )
        created_calls += 1

    return {"status": "seeded", "calls_created": created_calls, "reps_created": len(DEMO_REPS)}


# ─── Serve Frontend ────────────────────────────────────────────────────────────

FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")

if os.path.exists(FRONTEND_DIR):
    @app.get("/", include_in_schema=False)
    async def serve_frontend():
        return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))

    @app.get("/{full_path:path}", include_in_schema=False)
    async def catch_all(full_path: str):
        if not full_path.startswith("api"):
            index = os.path.join(FRONTEND_DIR, "index.html")
            if os.path.exists(index):
                return FileResponse(index)
        raise HTTPException(404)
