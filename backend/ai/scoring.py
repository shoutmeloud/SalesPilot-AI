"""
scoring.py — AI call analysis engine
Uses GPT-4o structured output to score and dissect every sales call.
"""

import json
import logging
from openai import OpenAI
from ..config import settings

logger = logging.getLogger(__name__)

# ─── Scoring Prompt ──────────────────────────────────────────────────────────

SCORING_SYSTEM_PROMPT = """You are a world-class sales call analyst and coach with expertise in B2B SaaS, consultative selling, and revenue enablement.

Your job is to analyze a sales call transcript and return a precise, honest evaluation.

SCORING RUBRIC:

1. OPENING (0-10): Rapport building, agenda setting, credibility establishment, energy/tone
2. DISCOVERY (0-10): Quality of questions asked, pain identification, need uncovering, active listening, budget/authority/timeline probing
3. PITCH (0-10): Relevance of solution to discovered needs, value articulation, differentiation, feature vs benefit language, social proof usage
4. OBJECTION_HANDLING (0-10): Objection identification, empathy shown, reframing quality, resolving concerns, not skipping objections
5. CLOSING (0-10): Commitment ask, urgency creation, next-steps clarity, follow-through, decision timeline set

SCORING SCALE:
9-10 = Elite (top 5% of reps)
7-8  = Strong (above average)
5-6  = Developing (average, clear gaps)
3-4  = Weak (significant coaching needed)
0-2  = Critical (fundamental issues)

GRADE SCALE (overall score):
90-100 = A+, 85-89 = A, 80-84 = A-, 75-79 = B+, 70-74 = B, 65-69 = B-, 60-64 = C+, 55-59 = C, 50-54 = C-, below 50 = D/F

Return ONLY a valid JSON object — no markdown, no preamble, no explanation outside the JSON.
Use exactly this schema (all fields required):

{
  "overall_score": <integer 0-100, weighted composite>,
  "grade": "<letter grade>",
  "categories": {
    "opening":             { "score": <0-10>, "notes": "<2-3 sentences>", "highlights": ["<str>"], "improvements": ["<str>"] },
    "discovery":           { "score": <0-10>, "notes": "<2-3 sentences>", "highlights": ["<str>"], "improvements": ["<str>"] },
    "pitch":               { "score": <0-10>, "notes": "<2-3 sentences>", "highlights": ["<str>"], "improvements": ["<str>"] },
    "objection_handling":  { "score": <0-10>, "notes": "<2-3 sentences>", "highlights": ["<str>"], "improvements": ["<str>"] },
    "closing":             { "score": <0-10>, "notes": "<2-3 sentences>", "highlights": ["<str>"], "improvements": ["<str>"] }
  },
  "talk_ratio": { "rep_percent": <integer>, "prospect_percent": <integer> },
  "objections": [
    {
      "objection": "<exact objection raised>",
      "rep_response": "<how rep responded — brief summary>",
      "handling_score": <1-10>,
      "effectiveness": "<good|poor|missed>",
      "suggested_response": "<ideal response the rep should have given>"
    }
  ],
  "closing_analysis": {
    "attempted_close": <true|false>,
    "close_type": "<direct|trial|assumptive|summary|none>",
    "next_steps_set": <true|false>,
    "next_steps_detail": "<what next steps were agreed>",
    "call_outcome": "<demo_booked|proposal_sent|follow_up|no_decision|lost|won>",
    "effectiveness_notes": "<2 sentences on closing effectiveness>"
  },
  "strengths": ["<specific strength observed>", "<...>", "<...>"],
  "coaching_priorities": ["<most urgent coaching action>", "<...>", "<...>"],
  "sentiment": {
    "overall": "<positive|neutral|negative>",
    "prospect_engagement": "<high|medium|low>",
    "rep_energy": "<high|medium|low>"
  },
  "metrics": {
    "questions_asked": <integer>,
    "objections_raised": <integer>,
    "filler_words_detected": <integer estimate>,
    "features_mentioned": ["<feature>"]
  },
  "one_line_summary": "<Single sentence describing the call outcome and key takeaway>"
}"""


def analyze_call(transcript: str, rep_name: str, duration_seconds: int = 0) -> dict:
    """
    Run GPT-4o analysis on a call transcript and return structured scores.

    Args:
        transcript: Full call transcript text
        rep_name: Sales rep's name (used for context)
        duration_seconds: Call duration for context

    Returns:
        Parsed analysis dict matching the schema above
    """
    if not transcript or len(transcript.strip()) < 100:
        raise ValueError("Transcript is too short to analyze (minimum ~100 characters)")

    duration_str = ""
    if duration_seconds:
        mins = duration_seconds // 60
        duration_str = f"Call duration: {mins} minutes.\n"

    user_prompt = f"""Analyze this sales call by {rep_name}.
{duration_str}
TRANSCRIPT:
{transcript}

Return ONLY the JSON analysis. No markdown fences."""

    client = OpenAI(api_key=settings.openai_api_key)

    logger.info(f"Analyzing call for {rep_name} ({len(transcript)} chars)")

    response = client.chat.completions.create(
        model=settings.model_name,
        messages=[
            {"role": "system", "content": SCORING_SYSTEM_PROMPT},
            {"role": "user",   "content": user_prompt},
        ],
        temperature=0.1,
        max_tokens=2500,
        response_format={"type": "json_object"},
    )

    raw = response.choices[0].message.content.strip()

    try:
        analysis = json.loads(raw)
    except json.JSONDecodeError as e:
        logger.error(f"JSON parse error: {e}\nRaw: {raw[:500]}")
        raise ValueError(f"AI returned malformed JSON: {e}")

    # Validate and normalise overall score
    score = int(analysis.get("overall_score", 0))
    analysis["overall_score"] = max(0, min(100, score))
    analysis["grade"] = _score_to_grade(analysis["overall_score"])

    # Attach token usage
    analysis["_token_usage"] = {
        "prompt": response.usage.prompt_tokens,
        "completion": response.usage.completion_tokens,
    }

    logger.info(f"Analysis complete — score: {analysis['overall_score']} ({analysis['grade']})")
    return analysis


def _score_to_grade(score: int) -> str:
    if score >= 90: return "A+"
    if score >= 85: return "A"
    if score >= 80: return "A-"
    if score >= 75: return "B+"
    if score >= 70: return "B"
    if score >= 65: return "B-"
    if score >= 60: return "C+"
    if score >= 55: return "C"
    if score >= 50: return "C-"
    return "D"


def compute_weighted_score(categories: dict) -> int:
    """Recompute weighted overall score from category scores."""
    w = settings
    weights = {
        "opening":            w.weight_opening,
        "discovery":          w.weight_discovery,
        "pitch":              w.weight_pitch,
        "objection_handling": w.weight_objection_handling,
        "closing":            w.weight_closing,
    }
    total = 0
    for cat, weight in weights.items():
        cat_score = categories.get(cat, {}).get("score", 0)
        total += (cat_score / 10) * weight
    return round(total)
