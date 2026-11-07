# summaryAPI.py

import os
import requests
from fastapi import APIRouter

router = APIRouter()

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")

MODEL_NAME = "openai/gpt-4o-mini"

latest_summary = {
    "summary": "No summary available."
}


def build_prompt(reports):
    """
    Build a constrained prompt so the model stays focused
    on injury updates.
    """

    formatted_reports = ""

    for report in reports:

        formatted_reports += f"""
Player: {report['player_name']}
Team: {report['team']}
Injury: {report['injury']}
Status: {report['status']}
Source: {report['source']}
Date: {report['report_date']}

"""

    return f"""
You are an NFL injury analyst.

Task:
Summarize these injury reports.

Requirements:
- One concise paragraph.
- Professional sports journalism tone.
- Mention players likely unavailable.
- Mention questionable players.
- Do not speculate.
- Do not invent information.
- Focus on actionable injury news.

Reports:

{formatted_reports}
"""


def generate_summary(reports):

    prompt = build_prompt(reports)

    response = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
            "Content-Type": "application/json"
        },
        json={
            "model": MODEL_NAME,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You provide concise NFL injury summaries."
                    )
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            "temperature": 0.1
        },
        timeout=60
    )

    response.raise_for_status()

    summary = (
        response.json()
        ["choices"][0]
        ["message"]["content"]
    )

    latest_summary["summary"] = summary

    return summary


@router.get("/summary")
async def get_summary():

    return latest_summary