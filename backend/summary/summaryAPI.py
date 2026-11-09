"""OpenRouter prompt construction and summary generation."""

import json
import os

import requests

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL_NAME = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")


def build_prompt(reports, player_id):
    """Format one player's reports and constrain the model to grounded output."""
    return "Summarize the following NFL injury reports in one concise paragraph. " \
        "Use only the information provided. Do not infer availability, predict " \
        "recovery, or add facts. Mention reported player names, teams, injuries, " \
        "and statuses where useful. If the reports conflict or omit a detail, " \
        "do not resolve it by guessing. These reports are for Sleeper player ID " + \
        f"{player_id}. Do not discuss any other player.\n\nReports:\n" + \
        json.dumps(reports, ensure_ascii=False, indent=2)


def generate_summary(reports, player_id):
    """Generate a single-paragraph summary using the configured OpenRouter model."""
    if not reports:
        return "No injury reports are currently available."

    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is not configured")

    response = requests.post(
        OPENROUTER_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": os.getenv("OPENROUTER_SITE_URL", "http://localhost:8000"),
            "X-Title": "NFL Injury Summarization Service",
        },
        json={
            "model": MODEL_NAME,
            "messages": [
                {
                    "role": "system",
                    "content": "You are a careful NFL injury report summarizer. "
                    "Return one concise paragraph and never add unsupported facts.",
                },
                {"role": "user", "content": build_prompt(reports, player_id)},
            ],
            "temperature": 0.2,
        },
        timeout=30,
    )
    response.raise_for_status()
    result = response.json()
    return result["choices"][0]["message"]["content"].strip()
