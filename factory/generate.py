
"""
Mixed Shorts Factory - AI production generator.
Creates five validated Shorts production JSON files.
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

from validate import check_production

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
API_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
OUTPUT_DIR = Path("productions/generated")
DEFAULT_COUNT = 5


def recent_titles():
    titles = []
    for path in Path("productions").rglob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            title = data.get("title")
            if isinstance(title, str):
                titles.append(title)
        except (OSError, json.JSONDecodeError, AttributeError):
            continue
    return titles[-50:]


def build_prompt(index, today, previous_titles):
    previous = "\n".join(f"- {title}" for title in previous_titles)
    return f"""
You are the creative producer of Mixed Shorts Factory,
a professional educational YouTube Shorts channel.

Create ONE original, engaging English-language YouTube Short.

Production number: {index} of 5
Date: {today}

Avoid repeating these previous video titles:
{previous or "No previous titles."}

CONTENT RULES:
- Choose an interesting, accurate, evergreen topic.
- Use a strong curiosity-driven opening.
- Explain one clear idea in simple, natural American English.
- Make the ending memorable.
- Do not invent scientific facts, statistics, quotations or sources.
- Do not use copyrighted characters or imitate named creators.
- Target narration length: approximately 85-125 words.
- Target video duration: 30-60 seconds.
- Use 5-8 scenes.
- Each scene narration must be no longer than 400 characters.

Return ONE JSON object only. No Markdown or explanations.

REQUIRED JSON STRUCTURE:
{{
  "schema_version": 1,
  "id": "short-lowercase-id",
  "title": "Video title",
  "voice": "female",
  "style": {{
    "theme": "dark",
    "accent_color": "#E94560"
  }},
  "music": {{
    "track": "auto",
    "volume": 0.12
  }},
  "scenes": [
    {{
      "narration": "Spoken English narration.",
      "headline": "Short headline",
      "background": {{
        "type": "generated",
        "style": "particles"
      }},
      "foreground": {{
        "type": "stickman",
        "action": "think",
        "position": "center"
      }},
      "sfx": "pop",
      "transition": "cut"
    }}
  ],
  "metadata": {{
    "youtube_title": "YouTube title",
    "description": "Short video description",
    "hashtags": ["#Shorts", "#Education"]
  }}
}}

ALLOWED VALUES:
voice: female, male
theme: dark, light, neon, warm
background type: generated, stock
generated style: gradient, particles, grid, waves
stock background also needs a short "query" field.
foreground type: stickman, motion, none
stickman action: idle, walk, wave, point, think, jump,
celebrate, shrug
position: left, center, right
motion template: title, big_number, list, compare, quote
sfx: none, whoosh, pop, ding, click
transition: cut, fade, slide, zoom

For motion foregrounds:
- title, big_number and quote need "text".
- compare needs "left" and "right".
- list needs "items" (2-5 short strings).
- "subtext" is optional.

Use only allowed values. Keep all text concise.
Make this video different from the previous titles.
"""


def call_gemini(prompt, api_key):
    body = {
        "model": MODEL,
        "input": prompt
    }

    request = urllib.request.Request(
        API_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"Gemini API returned HTTP {exc.code}: {detail[:1000]}"
        ) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error: {exc.reason}") from exc

    if result.get("status") != "completed":
        raise RuntimeError(
            f"Gemini interaction status: {result.get('status', 'unknown')}"
        )

    text_parts = []
    for step in result.get("steps", []):
        if step.get("type") == "model_output":
            for part in step.get("content", []):
                if part.get("type") == "text":
                    text_parts.append(part.get("text", ""))

    output = "\n".join(text_parts).strip()
    if not output:
        raise RuntimeError("Gemini returned no text output.")

    output = re.sub(r"^```(?:json)?\s*", "", output)
    output = re.sub(r"\s*```$", "", output)
    return json.loads(output)



def generate_one(index, today, previous_titles, api_key):
    prompt = build_prompt(index, today, previous_titles)
    max_attempts = 5

    for attempt in range(1, max_attempts + 1):
        try:
            data = call_gemini(prompt, api_key)
            clean, errors, warnings = check_production(data)

            if errors:
                details = "\n".join(errors)
                raise ValueError(
                    f"Validator rejected the production:\n{details}"
                )

            return clean, warnings

        except (RuntimeError, ValueError, json.JSONDecodeError) as exc:
            print(
                f"Attempt {attempt}/{max_attempts} "
                f"failed for video {index}: {exc}"
            )

            if attempt == max_attempts:
                raise

            error_text = str(exc)

            if "HTTP 429" in error_text:
                wait_seconds = 65
            elif "HTTP 503" in error_text:
                wait_seconds = min(20 * attempt, 90)
            else:
                wait_seconds = 10 * attempt

            print(f"Waiting {wait_seconds} seconds before retry...")
            time.sleep(wait_seconds)



def save_production(data, today, index):
    folder = OUTPUT_DIR / today
    folder.mkdir(parents=True, exist_ok=True)

    filename = f"short-{index:02d}-{data['id']}.json"
    path = folder / filename

    if path.exists():
        raise FileExistsError(f"Refusing to overwrite existing file: {path}")

    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8"
    )
    return path


def main():
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print("ERROR: GEMINI_API_KEY secret is missing.")
        return 1

    count = DEFAULT_COUNT
    if len(sys.argv) > 1:
        try:
            count = int(sys.argv[1])
        except ValueError:
            print("Usage: python factory/generate.py [number]")
            return 1

    if not 1 <= count <= 5:
        print("Choose a number from 1 to 5.")
        return 1

    today = date.today().isoformat()
    titles = recent_titles()
    successful = 0

    print(f"Generating {count} Shorts for {today}...")

    for index in range(1, count + 1):
        print(f"\nGenerating video {index}/{count}...")

        try:
            clean, warnings = generate_one(
                index, today, titles, api_key
            )
            path = save_production(clean, today, index)
            titles.append(clean["title"])
            successful += 1

            print(f"SUCCESS: {path}")
            print(f"Title: {clean['title']}")
            print(f"Estimated duration: {clean['estimated_seconds']}s")

            for warning in warnings:
                print(f"WARNING: {warning}")

        except Exception as exc:
            print(f"FAILED: video {index}: {exc}")

        if index < count:
            time.sleep(15)

    print(f"\nFinished: {successful}/{count} videos generated.")
    return 0 if successful == count else 1


if __name__ == "__main__":
    sys.exit(main())
