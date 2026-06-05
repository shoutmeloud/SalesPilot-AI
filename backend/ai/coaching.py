"""
coaching.py — Personalised coaching message generation and Slack delivery
"""

import logging
import json
import httpx
from openai import OpenAI
from ..config import settings

logger = logging.getLogger(__name__)

# ─── Coaching Message Generator ──────────────────────────────────────────────

COACHING_PROMPT = """You are an empathetic, direct sales coach.
Write a personalised coaching feedback message for {rep_name} based on their call analysis.

Tone: Encouraging but honest. Specific, not generic. Focus on the top 2-3 most impactful improvements.
Format: Use short paragraphs. No bullet lists — write as if you're speaking to them directly.
Length: 120-160 words maximum.

Call summary: {summary}
Overall score: {score}/100 ({grade})
Top strengths: {strengths}
Top coaching priorities: {priorities}

Start with one line of genuine recognition, then address what to work on and why it matters to their results."""


def generate_coaching_message(analysis: dict, rep_name: str) -> str:
    """Generate a warm, specific coaching blurb from the full analysis."""
    client = OpenAI(api_key=settings.openai_api_key)
    prompt = COACHING_PROMPT.format(
        rep_name=rep_name,
        summary=analysis.get("one_line_summary", ""),
        score=analysis.get("overall_score", 0),
        grade=analysis.get("grade", ""),
        strengths=", ".join(analysis.get("strengths", [])[:2]),
        priorities=", ".join(analysis.get("coaching_priorities", [])[:2]),
    )
    resp = client.chat.completions.create(
        model=settings.model_name,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
        max_tokens=250,
    )
    return resp.choices[0].message.content.strip()


# ─── Slack Delivery ──────────────────────────────────────────────────────────

def _grade_emoji(grade: str) -> str:
    if grade.startswith("A"):  return "🟢"
    if grade.startswith("B"):  return "🔵"
    if grade.startswith("C"):  return "🟡"
    return "🔴"


def _score_bar(score: int, width: int = 10) -> str:
    filled = round(score / 10)
    return "█" * filled + "░" * (width - filled)


def build_slack_blocks(call: dict, analysis: dict, coaching_msg: str) -> list[dict]:
    """
    Build Slack Block Kit payload for a call review notification.
    Rich, scannable format reps and managers will actually read.
    """
    grade = analysis.get("grade", "?")
    score = analysis.get("overall_score", 0)
    emoji = _grade_emoji(grade)
    cats  = analysis.get("categories", {})
    closing = analysis.get("closing_analysis", {})
    outcome = closing.get("call_outcome", "unknown").replace("_", " ").title()

    cat_lines = "\n".join([
        f"• *{k.replace('_', ' ').title()}*: {v.get('score', 0)}/10  {_score_bar(v.get('score', 0))}"
        for k, v in cats.items()
    ])

    objections = analysis.get("objections", [])
    obj_text = ""
    if objections:
        obj_lines = [f"  ›  _{o['objection']}_ → {o['effectiveness'].upper()}" for o in objections[:3]]
        obj_text = "\n".join(obj_lines)

    priorities = analysis.get("coaching_priorities", [])
    priorities_text = "\n".join([f"  {i+1}. {p}" for i, p in enumerate(priorities[:3])])

    blocks = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"📞 Call Review — {call.get('rep_name', 'Rep')}",
            }
        },
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": f"*Score*\n{emoji} {score}/100 ({grade})"},
                {"type": "mrkdwn", "text": f"*Outcome*\n{outcome}"},
                {"type": "mrkdwn", "text": f"*Prospect*\n{call.get('prospect_name', 'Unknown')}"},
                {"type": "mrkdwn", "text": f"*Duration*\n{call.get('duration_seconds', 0) // 60} min"},
            ]
        },
        {"type": "divider"},
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Category Breakdown*\n{cat_lines}"
            }
        },
    ]

    if obj_text:
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Objections Handled*\n{obj_text}"
            }
        })

    blocks += [
        {"type": "divider"},
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*🎯 Coaching Priorities*\n{priorities_text}"
            }
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*💬 Coach's Note*\n_{coaching_msg}_"
            }
        },
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"SalesPilot AI • Call ID: `{call.get('id', '')[:8]}`"
                }
            ]
        }
    ]

    return blocks


async def send_to_slack(
    call: dict,
    analysis: dict,
    coaching_msg: str,
    channel: str = "",
    rep_slack_id: str = "",
) -> dict:
    """
    Send a call review to Slack.
    Posts to the team channel and optionally DMs the rep directly.
    """
    if not settings.slack_webhook_url and not settings.slack_bot_token:
        logger.warning("Slack not configured — skipping delivery")
        return {"status": "skipped", "reason": "slack_not_configured"}

    blocks = build_slack_blocks(call, analysis, coaching_msg)
    results = {}

    # 1. Post to team channel via incoming webhook
    if settings.slack_webhook_url:
        payload = {
            "text": f"📞 Call Review: {call.get('rep_name')} — {analysis.get('overall_score')}/100 ({analysis.get('grade')})",
            "blocks": blocks,
        }
        async with httpx.AsyncClient() as client:
            resp = await client.post(settings.slack_webhook_url, json=payload, timeout=10)
            results["webhook"] = {"status": resp.status_code, "ok": resp.status_code == 200}
            logger.info(f"Slack webhook: {resp.status_code}")

    # 2. DM the rep via Bot Token (if configured + rep has a Slack ID)
    if settings.slack_bot_token and rep_slack_id:
        dm_payload = {
            "channel": rep_slack_id,
            "text": f"Your call review is in! Score: {analysis.get('overall_score')}/100",
            "blocks": blocks,
        }
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                "https://slack.com/api/chat.postMessage",
                headers={"Authorization": f"Bearer {settings.slack_bot_token}"},
                json=dm_payload,
                timeout=10,
            )
            data = resp.json()
            results["dm"] = {"ok": data.get("ok"), "error": data.get("error")}
            logger.info(f"Slack DM to {rep_slack_id}: {data.get('ok')}")

    return results
