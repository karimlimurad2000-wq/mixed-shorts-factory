
"""
Mixed Shorts Factory - AI production generator V2.
Automatic model fallback and quota protection.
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

MODELS = list(dict.fromkeys([
    os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite"),
    "gemini-3.1-flash-lite",
    "gemini-3.8-flash"
]))

API_URL = (
    "https://generativelanguage.googleapis.com"
    "/v1beta/interactions"
)

OUTPUT_DIR = Path("productions/generated")
DEFAULT_COUNT = 5
MAX_ATTEMPTS = 2
DISABLED_MODELS = set()


class GeminiAPIError(RuntimeError):
    def __init__(self, status, detail):
        self.status = status
        super().__init__(f"HTTP {status}: {detail}")


def recent_titles():
    titles = []

    for path in Path("productions").rglob("*.json"):
        try:
            data = json.loads(
                path.read_text(encoding="utf-8")
            )
            title = data.get("title")

            if isinstance(title, str):
                titles.append(title)

        except (OSError, json.JSONDecodeError, AttributeError):
            continue

    return titles[-50:]


def build_prompt(index, today, previous_titles):
    previous = "\n".join(
        f"- {title}" for title in previous_titles
    )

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


def call_gemini(prompt, api_key, model):
    body = {
        "model": model,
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
        with urllib.request.urlopen(
            request, timeout=90
        ) as response:
            result = json.loads(
                response.read().decode("utf-8")
            )

    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(
            "utf-8", errors="replace"
        )
        raise GeminiAPIError(
            exc.code, detail[:1000]
        ) from exc

    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(
            f"Network error: {exc}"
        ) from exc

    if result.get("status") != "completed":
        raise RuntimeError(
            f"Interaction status: {result.get('status')}"
        )

    text_parts = []

    for step in result.get("steps", []):
        if step.get("type") == "model_output":
            for part in step.get("content", []):
                if part.get("type") == "text":
                    text_parts.append(
                        part.get("text", "")
                    )

    output = "\n".join(text_parts).strip()

    if not output:
        raise RuntimeError("Gemini returned no text.")

    output = re.sub(
        r"^```(?:json)?\s*",
        "",
        output,
        flags=re.IGNORECASE
    )

    output = re.sub(r"\s*```$", "", output)

    data = json.loads(output)

    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object.")

    return data


def generate_one(index, today, previous_titles, api_key):
    prompt = build_prompt(index, today, previous_titles)
    last_error = "No available models."

    for model in MODELS:

        if model in DISABLED_MODELS:
            continue

        print(f"Using model: {model}", flush=True)

        for attempt in range(1, MAX_ATTEMPTS + 1):

            try:
                data = call_gemini(
                    prompt, api_key, model
                )

                clean, errors, warnings = check_production(data)

                if errors:
                    raise ValueError(
                        "Validator rejected production:\n"
                        + "\n".join(errors)
                    )

                print(
                    f"Model successful: {model}",
                    flush=True
                )

                return clean, warnings

            except GeminiAPIError as exc:
                last_error = str(exc)

                print(
                    f"Model {model}, attempt "
                    f"{attempt}/{MAX_ATTEMPTS}: {exc}",
                    flush=True
                )

                if exc.status in (401, 403):
                    raise

                if exc.status in (429, 404, 402, 400):
                    print(
                        f"Disabling model: {model}",
                        flush=True
                    )
                    DISABLED_MODELS.add(model)
                    break

                if exc.status in (500, 502, 503, 504):
                    if attempt < MAX_ATTEMPTS:
                        print(
                            "Retrying in 15 seconds...",
                            flush=True
                        )
                        time.sleep(15)
                    else:
                        DISABLED_MODELS.add(model)

                else:
                    raise

            except (RuntimeError, ValueError) as exc:
                last_error = str(exc)

                print(
                    f"Attempt {attempt} failed: {exc}",
                    flush=True
                )

                if attempt < MAX_ATTEMPTS:
                    time.sleep(10)

        print(
            "Switching to next available model...",
            flush=True
        )

    raise RuntimeError(
        f"All available models failed: {last_error}"
    )


def save_production(data, today, index):
    folder = OUTPUT_DIR / today
    folder.mkdir(parents=True, exist_ok=True)

    filename = f"short-{index:02d}-{data['id']}.json"
    path = folder / filename

    if path.exists():
        raise FileExistsError(
            f"Refusing to overwrite: {path}"
        )

    path.write_text(
        json.dumps(
            data, indent=2, ensure_ascii=False
        ) + "\n",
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

    print("Mixed Shorts Factory V2", flush=True)
    print(f"Available models: {MODELS}", flush=True)

    print(
        f"Generating {count} Shorts for {today}...",
        flush=True
    )

    for index in range(1, count + 1):

        if all(
            model in DISABLED_MODELS
            for model in MODELS
        ):
            print(
                "STOP: All models are unavailable.",
                flush=True
            )
            break

        print(
            f"\nGenerating video {index}/{count}...",
            flush=True
        )

        existing = list(
            (OUTPUT_DIR / today).glob(
                f"short-{index:02d}-*.json"
            )
        )

        if existing:
            print(
                f"SKIPPED: {existing[0]} already exists.",
                flush=True
            )
            successful += 1
            continue

        try:
            clean, warnings = generate_one(
                index, today, titles, api_key
            )

            path = save_production(
                clean, today, index
            )

            titles.append(clean["title"])
            successful += 1

            print(f"SUCCESS: {path}", flush=True)
            print(
                f"Title: {clean['title']}",
                flush=True
            )

            print(
                f"Estimated duration: "
                f"{clean['estimated_seconds']}s",
                flush=True
            )

            for warning in warnings:
                print(f"WARNING: {warning}", flush=True)

        except GeminiAPIError as exc:
            print(f"API ERROR: {exc}", flush=True)
            break

        except Exception as exc:
            print(
                f"FAILED: video {index}: {exc}",
                flush=True
            )

        if index < count and not all(
            model in DISABLED_MODELS
            for model in MODELS
        ):
            time.sleep(15)

    print(
        f"\nFinished: {successful}/{count} videos generated.",
        flush=True
    )

    return 0 if successful == count else 1


if __name__ == "__main__":
    sys.exit(main())
