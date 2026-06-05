# 🎯 SalesPilot AI — Sales Performance Coaching Platform

> **Automatically review calls, score performance, identify coaching opportunities, and track consultant improvement — powered by GPT-4o.**

![Python](https://img.shields.io/badge/Python-3.11+-blue?style=flat-square&logo=python)
![FastAPI](https://img.shields.io/badge/FastAPI-0.111-green?style=flat-square&logo=fastapi)
![OpenAI](https://img.shields.io/badge/GPT--4o-Powered-orange?style=flat-square&logo=openai)
![Whisper](https://img.shields.io/badge/Whisper-Transcription-purple?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-lightgrey?style=flat-square)

---

## ✨ Overview

SalesPilot AI is a **production-ready AI sales coaching platform** that automatically ingests call recordings or transcripts, runs a comprehensive 5-category analysis using GPT-4o, delivers coaching feedback directly to reps on Slack, and tracks team improvement over time on a live dashboard.

### Key Features

| Feature | Description |
|---|---|
| 🎙 **Audio Transcription** | Upload call recordings — Whisper AI converts to transcript automatically |
| 🤖 **AI Scoring Engine** | GPT-4o scores 5 categories: Opening, Discovery, Pitch, Objection Handling, Closing |
| 🛡 **Objection Analysis** | Identifies every objection, rates how it was handled, suggests ideal responses |
| 🎯 **Closing Analysis** | Assesses close type, whether next steps were set, and call outcome |
| 📊 **Performance Dashboard** | Team KPIs, weekly trend chart, rep leaderboard |
| 🏆 **Consultant Scorecards** | Per-rep category breakdowns and improvement tracking |
| 💬 **Slack Delivery** | Auto-posts call reviews to team channel + DMs the rep directly |
| 🔌 **Webhook Integrations** | Auto-ingest from Zoom, Fathom, and GoHighLevel |
| ⚡ **Demo Mode** | One-click seed of realistic mock data — no API key needed to explore |

---

## 🏗️ Architecture

```
┌───────────────────────────────────────────────────────────────────┐
│                        SalesPilot AI                               │
├─────────────────────┬─────────────────────────────────────────────┤
│   Frontend (SPA)    │          Backend (FastAPI)                   │
│                     │                                              │
│  ┌───────────────┐  │  ┌────────────┐  ┌──────────────────────┐  │
│  │  Dashboard    │  │  │  Whisper   │  │   GPT-4o Scoring     │  │
│  │  Call Library │◄─┼─►│  Transcribe│─►│   5-Category Rubric  │  │
│  │  Scorecards   │  │  └────────────┘  │   Objection Analysis │  │
│  │  Upload Form  │  │                  │   Closing Analysis   │  │
│  └───────────────┘  │  ┌────────────┐  └──────────┬───────────┘  │
│                     │  │  Webhooks  │             │               │
│                     │  │  Zoom      │             ▼               │
│                     │  │  Fathom    │  ┌──────────────────────┐  │
│                     │  │  GHL       │  │   Coaching Engine    │  │
│                     │  └────────────┘  │   + Slack Delivery   │  │
│                     │                  └──────────────────────┘  │
│                     │  ┌─────────────────────────────────────┐   │
│                     │  │         SQLite (salespilot.db)      │   │
│                     │  └─────────────────────────────────────┘   │
└─────────────────────┴─────────────────────────────────────────────┘
```

### Scoring Rubric Weights

| Category | Weight | What It Measures |
|---|---|---|
| Discovery | 25% | Questions asked, pain identified, BANT probing |
| Objection Handling | 25% | Empathy, reframing, resolution quality |
| Pitch | 20% | Relevance, value articulation, differentiation |
| Closing | 15% | Commitment ask, urgency, next steps |
| Opening | 15% | Rapport, agenda, credibility |

Weights are fully configurable via environment variables.

---

## 🚀 Quick Start

### Prerequisites
- Python 3.11+
- OpenAI API key → [platform.openai.com](https://platform.openai.com)

---

### Option A — Run Locally

```bash
# 1. Clone
git clone https://github.com/your-username/SalesPilot-AI.git
cd SalesPilot-AI

# 2. Virtual environment
python -m venv venv
source venv/bin/activate     # Windows: venv\Scripts\activate

# 3. Install
pip install -r backend/requirements.txt

# 4. Configure
cp .env.example .env
# Add your OPENAI_API_KEY in .env

# 5. Run
cd backend
uvicorn main:app --reload --port 8000
```

Open **http://localhost:8000** → click **"⚡ Load Demo Data"** to see the full dashboard instantly.

---

### Option B — Docker

```bash
git clone https://github.com/your-username/SalesPilot-AI.git
cd SalesPilot-AI
cp .env.example .env
# Add your OPENAI_API_KEY

docker-compose up --build
# → http://localhost:8000
```

---

## 📡 API Reference

Full Swagger docs at `http://localhost:8000/docs`.

### Call Ingestion

```
# Upload audio file (Whisper transcription + AI scoring)
POST /api/calls/upload-audio
Content-Type: multipart/form-data
  file: <audio file>
  rep_name: "Alex Chen"
  prospect_name: "Acme Corp"
  call_date: "2024-01-15"

# Submit transcript directly
POST /api/calls/submit-transcript
{
  "rep_name": "Alex Chen",
  "transcript": "[Alex]: Good morning...",
  "prospect_name": "Acme Corp",
  "call_date": "2024-01-15",
  "duration_seconds": 1920
}
```

### Query & Management

```
GET  /api/calls                    # List all calls (filter by rep, status)
GET  /api/calls/{id}               # Full call detail + analysis
POST /api/calls/{id}/reanalyze     # Re-run AI analysis
POST /api/calls/{id}/send-slack    # Send review to Slack

GET  /api/dashboard/stats          # KPIs + weekly trend
GET  /api/dashboard/leaderboard    # Rep rankings
GET  /api/reps/{id}/scorecard      # Individual rep breakdown

POST /api/demo/seed                # Load realistic demo data
```

### Webhook Endpoints

```
POST /api/webhooks/zoom    # Zoom recording.completed
POST /api/webhooks/fathom  # Fathom call.completed
POST /api/webhooks/ghl     # GoHighLevel CALL_RECORDING
```

### Sample Analysis Response

```json
{
  "overall_score": 78,
  "grade": "B+",
  "categories": {
    "opening":            { "score": 8, "notes": "Strong rapport and clear agenda." },
    "discovery":          { "score": 7, "notes": "Good questions but moved to pitch too early." },
    "pitch":              { "score": 8, "notes": "Solution aligned well with stated pain." },
    "objection_handling": { "score": 6, "notes": "Handled price objection but skipped timeline concern." },
    "closing":            { "score": 7, "notes": "Trial close worked; next steps confirmed." }
  },
  "objections": [
    {
      "objection": "We already have a solution for this",
      "rep_response": "Pivoted to gap analysis",
      "handling_score": 7,
      "effectiveness": "good",
      "suggested_response": "That's great! What gaps, if any, are you still experiencing with it?"
    }
  ],
  "closing_analysis": {
    "attempted_close": true,
    "close_type": "trial",
    "next_steps_set": true,
    "call_outcome": "demo_booked"
  },
  "strengths": ["Active listening", "Strong product knowledge", "Positive energy"],
  "coaching_priorities": ["Improve discovery depth", "Better objection reframes", "Reduce filler words"],
  "talk_ratio": { "rep_percent": 65, "prospect_percent": 35 }
}
```

---

## 🔌 Integration Setup

### Zoom
1. Go to [Zoom App Marketplace](https://marketplace.zoom.us) → Create App → Webhooks Only
2. Add Event Subscription → `recording.completed`
3. Endpoint URL: `https://your-domain.com/api/webhooks/zoom`
4. Copy the Verification Token → set as `ZOOM_WEBHOOK_SECRET` in `.env`

### Fathom
1. Go to Fathom Settings → Integrations → Webhooks
2. Add webhook: `https://your-domain.com/api/webhooks/fathom`
3. Event: `call.completed`

### GoHighLevel
1. GHL → Settings → Integrations → Webhooks
2. Event: `Call Recording`
3. URL: `https://your-domain.com/api/webhooks/ghl`

### Slack
1. Create a Slack App at [api.slack.com](https://api.slack.com/apps)
2. Enable Incoming Webhooks → copy URL → set as `SLACK_WEBHOOK_URL`
3. Optional: Add `chat:write` OAuth scope for rep DMs → set `SLACK_BOT_TOKEN`

---

## ⚙️ Configuration

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | — | **Required.** OpenAI API key |
| `MODEL_NAME` | `gpt-4o` | LLM for analysis (gpt-4o-mini for lower cost) |
| `WHISPER_MODEL` | `whisper-1` | Transcription model |
| `SLACK_WEBHOOK_URL` | — | Team channel webhook |
| `SLACK_BOT_TOKEN` | — | Rep DM token |
| `WEIGHT_DISCOVERY` | `25` | Scoring weight for Discovery (%) |
| `WEIGHT_OBJECTION_HANDLING` | `25` | Scoring weight for Objections (%) |
| `WEIGHT_PITCH` | `20` | Scoring weight for Pitch (%) |
| `WEIGHT_CLOSING` | `15` | Scoring weight for Closing (%) |
| `WEIGHT_OPENING` | `15` | Scoring weight for Opening (%) |
| `DATABASE_URL` | `sqlite:///./salespilot.db` | SQLite path |
| `DEBUG` | `false` | Enable debug logging |

---

## 🗂️ Project Structure

```
SalesPilot-AI/
├── backend/
│   ├── main.py                  # FastAPI app, all routes, demo seeder
│   ├── config.py                # Pydantic env-driven settings
│   ├── requirements.txt
│   ├── ai/
│   │   ├── transcription.py     # Whisper audio-to-text
│   │   ├── scoring.py           # GPT-4o 5-category analysis
│   │   └── coaching.py          # Coaching messages + Slack Block Kit
│   ├── integrations/
│   │   └── webhooks.py          # Zoom / Fathom / GHL normalizers
│   └── storage/
│       └── database.py          # SQLite CRUD layer
├── frontend/
│   └── index.html               # Full SPA — dashboard, calls, scorecards, upload
├── .env.example
├── .gitignore
├── docker-compose.yml
├── Dockerfile
└── README.md
```

---

## 🔧 Extending SalesPilot AI

### Custom Scoring Rubric

Edit `SCORING_SYSTEM_PROMPT` in `backend/ai/scoring.py` to add industry-specific criteria:

```python
# Add to rubric for SaaS discovery calls
"""
6. TECHNICAL_FIT (0-10): Cloud architecture questions, integration requirements,
   security/compliance probing, IT stakeholder identification
"""
```

### Add a New Integration (e.g., Gong, Chorus, Otter.ai)

```python
# In backend/integrations/webhooks.py
def parse_gong_webhook(payload: dict) -> Optional[CallIngestion]:
    data = payload.get("metaData", {})
    return CallIngestion(
        source="gong",
        rep_name=data.get("primaryUserId", "Unknown"),
        transcript=payload.get("transcript"),
        ...
    )
```

Then register it in `normalize_webhook()` and add `POST /api/webhooks/gong` in `main.py`.

### Swap to PostgreSQL

```python
# config.py
DATABASE_URL=postgresql://user:password@localhost:5432/salespilot

# database.py — replace sqlite3 with psycopg2 or asyncpg
```

### Use a Local LLM (Ollama)

```python
# ai/scoring.py — swap OpenAI client for Ollama
from openai import OpenAI
client = OpenAI(base_url="http://localhost:11434/v1", api_key="ollama")
response = client.chat.completions.create(model="llama3.1", ...)
```

---

## 📊 Use Cases

- **Sales managers** — weekly review of all rep calls without manual listening
- **Sales enablement** — identify objection patterns across the team
- **New rep onboarding** — benchmark quality from day one with automated feedback
- **RevOps** — correlate call scores with CRM deal outcomes
- **Sales training providers** — automated coach-like feedback at scale

---

## 🛡️ Security Notes

- API keys loaded from env vars — never hardcoded
- Webhook signatures verified (Zoom HMAC-SHA256)
- Audio files stored locally — not forwarded to any third party except OpenAI
- SQLite db is gitignored — no call data in version control
- For production: replace SQLite with PostgreSQL and add auth middleware

---

## 📄 License

MIT — see [LICENSE](LICENSE) for details.

---

## 🙋 FAQ

**Q: Can I use this without an OpenAI key?**
Yes — click "⚡ Load Demo Data" on the sidebar to see the full dashboard with realistic mock data. No API key needed for demo mode.

**Q: What audio formats are supported?**
MP3, MP4, M4A, WAV, WEBM up to 25 MB (Whisper API limit). For longer calls, split the audio or paste the transcript directly.

**Q: How long does analysis take?**
Transcription: ~30s for a 30-min call. Scoring: ~10–15s. The UI shows the status (pending → analyzing → complete) in real time.

**Q: Can I analyze calls in bulk?**
Hit `POST /api/calls/submit-transcript` in a loop, or configure Zoom/Fathom webhooks to ingest automatically as calls complete.

**Q: Is there a cost estimate?**
A typical 30-min call: ~$0.006 for Whisper + ~$0.015 for GPT-4o analysis = ~$0.02/call. GPT-4o-mini reduces analysis to ~$0.001/call.
