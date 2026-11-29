
"""
Mixed Shorts Factory - AI Generator V3
Automatic fallback, structured JSON and validation.
"""

import json
import re
import os
import sys
import time
import urllib.request
import urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path

from validate import check_production, load_production

MODELS = [
    "gemini-3.1-flash-lite",
    "gemini-3.8-flash"
]

API_URL = (
    "https://generativelanguage.googleapis.com"
    "/v1beta/interactions"
)

OUTPUT_DIR = Path("productions/generated")
DEFAULT_COUNT = 5
MAX_ATTEMPTS = 2
DISABLED_MODELS = set()

THEMES = ["dark", "neon", "light", "warm"]
COLORS = ["#E94560", "#00D4FF", "#FFD166", "#06D6A0"]
BACKGROUNDS = ["gradient", "particles", "grid", "waves"]
ACTIONS = ["think", "point", "wave", "walk", "jump", "celebrate"]
POSITIONS = ["center", "left", "right"]

AI_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "description": {"type": "string"},
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "narration": {"type": "string"},
                    "headline": {"type": "string"}
                },
                "required": ["narration", "headline"]
            }
        }
    },
    "required": ["title", "description", "scenes"]
}


class GeminiAPIError(RuntimeError):

    def __init__(self, status, detail):
        self.status = status
        super().__init__(f"HTTP {status}: {detail}")


def log(message):
    print(message, flush=True)


def recent_titles():
    titles = []

    files = sorted(
        Path("productions").rglob("*.json"),
        key=lambda p: p.stat().st_mtime
    )

    for path in files:
        try:
            data = json.loads(
                path.read_text(encoding="utf-8")
            )

            title = data.get("title")

            if isinstance(title, str):
                titles.append(title)

        except (OSError, ValueError, AttributeError):
            continue

    return titles[-100:]


def title_key(title):
    return re.sub(
        r"\W+", "", title.casefold()
    )


def shorten(text, limit):
    if not isinstance(text, str):
        raise ValueError("Expected text.")

    text = " ".join(text.split())

    if not text:
        raise ValueError("Empty text.")

    if len(text) <= limit:
        return text

    return text[:limit - 3].rstrip() + "..."


def build_prompt(index, today, titles, feedback=""):
    previous = "\n".join(
        f"- {title}" for title in titles[-50:]
    )

    topics = [
        "Science and nature",
        "History and inventions",
        "Space and technology",
        "Animals and the human body",
        "Interesting facts and psychology"
    ]

    category = topics[(index - 1) % len(topics)]

    return f"""
You are the creative producer of Mixed Shorts Factory.

Create ONE original English educational YouTube Short.

Date: {today}
Video number: {index}
Topic category: {category}

CONTENT REQUIREMENTS:

- Use accurate and interesting facts.
- Start with a powerful curiosity-driven hook.
- Explain one clear idea.
- Use natural American English.
- Make the ending memorable.
- Do not invent statistics or scientific claims.
- Do not use copyrighted characters.
- Do not imitate named creators.
- Avoid misleading clickbait.
- Write 5 to 8 scenes.
- Total narration: 85 to 125 words.
- Each narration: maximum 400 characters.
- Each headline: maximum 40 characters.
- Video title: maximum 100 characters.
- Description: maximum 300 characters.
- All text must be non-empty.
- Return JSON only.

Do not repeat these previous video titles:

{previous or "No previous titles."}

Previous validation feedback:
{feedback or "None."}

Required JSON:

{{
  "title": "Interesting video title",
  "description": "Accurate video description",
  "scenes": [
    {{
      "narration": "English spoken narration.",
      "headline": "Short headline"
    }}
  ]
}}

Return 5-8 complete scenes.
Check all requirements before responding.
"""


def call_gemini(prompt, api_key, model):

    body = {
        "model": model,
        "input": prompt,
        "response_format": {
            "type": "text",
            "mime_type": "application/json",
            "schema": AI_SCHEMA
        }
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
            exc.code, detail[:1500]
        ) from exc

    except (urllib.error.URLError, TimeoutError) as exc:

        raise RuntimeError(
            f"Network error: {exc}"
        ) from exc

    if result.get("status") != "completed":

        raise RuntimeError(
            "Interaction status: "
            + str(result.get("status"))
        )

    parts = []

    for step in result.get("steps", []):

        if step.get("type") == "model_output":

            for part in step.get("content", []):

                if part.get("type") == "text":
                    parts.append(part.get("text", ""))

    # Compatibility with older response structures.

    if not parts:
        for part in result.get("outputs", []):
            if part.get("type") == "text":
                parts.append(part.get("text", ""))

    output = "\n".join(parts).strip()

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


def make_production(ai, today, index):

    title = shorten(ai.get("title"), 100)

    description = shorten(
        ai.get("description"), 300
    )

    slug = re.sub(
        r"[^a-z0-9]+",
        "-",
        title.lower()
    ).strip("-")

    slug = slug[:38].strip("-") or "education"

    production_id = (
        f"short-{today}-{index:02d}-{slug}"
    )[:60].strip("-")

    raw_scenes = ai.get("scenes")

    if not isinstance(raw_scenes, list):
        raise ValueError("Scenes must be a list.")

    if not 5 <= len(raw_scenes) <= 8:
        raise ValueError("Use 5 to 8 scenes.")

    scenes = []
    total_words = 0

    for number, scene in enumerate(raw_scenes):

        if not isinstance(scene, dict):
            raise ValueError(
                f"Scene {number + 1} must be an object."
            )

        narration = scene.get("narration")

        if not isinstance(narration, str):
            raise ValueError("Narration must be text.")

        narration = " ".join(narration.split())

        if not narration:
            raise ValueError("Empty narration.")

        if len(narration) > 400:
            raise ValueError(
                f"Scene {number + 1}: narration "
                "exceeds 400 characters."
            )

        headline = shorten(
            scene.get("headline"), 40
        )

        total_words += len(narration.split())

        background = BACKGROUNDS[
            (number + index) % len(BACKGROUNDS)
        ]

        if number % 3 == 1:

            foreground = {
                "type": "motion",
                "template": "title",
                "text": headline
            }

        else:

            foreground = {
                "type": "stickman",
                "action": ACTIONS[
                    number % len(ACTIONS)
                ],
                "position": POSITIONS[
                    number % len(POSITIONS)
                ]
            }

        scene_data = {
            "narration": narration,
            "headline": headline,
            "background": {
                "type": "generated",
                "style": background
            },
            "foreground": foreground,
            "sfx": (
                "pop" if number == 0 else "none"
            ),
            "transition": (
                "fade" if number % 2 == 0 else "cut"
            )
        }

        scenes.append(scene_data)

    estimated_seconds = (
        total_words / 2.6
        + 0.3 * len(scenes)
    )

    if not 30 <= estimated_seconds <= 60:

        raise ValueError(
            f"Narration is {total_words} words "
            f"and approximately {estimated_seconds:.1f}s. "
            "Target 85-125 words."
        )

    production = {
        "schema_version": 1,
        "id": production_id,
        "title": title,
        "voice": (
            "female" if index % 2 else "male"
        ),
        "style": {
            "theme": THEMES[
                (index - 1) % len(THEMES)
            ],
            "accent_color": COLORS[
                (index - 1) % len(COLORS)
            ]
        },
        "music": {
            "track": "auto",
            "volume": 0.12
        },
        "scenes": scenes,
        "metadata": {
            "youtube_title": title,
            "description": description,
            "hashtags": [
                "#Shorts",
                "#Education",
                "#Facts",
                "#DidYouKnow"
            ]
        }
    }

    return production


def generate_one(index, today, titles, api_key):

    last_error = "No available model."
    feedback = ""

    for model in MODELS:

        if model in DISABLED_MODELS:
            continue

        log(f"Using model: {model}")

        for attempt in range(1, MAX_ATTEMPTS + 1):

            try:

                prompt = build_prompt(
                    index, today, titles, feedback
                )

                ai_data = call_gemini(
                    prompt, api_key, model
                )

                data = make_production(
                    ai_data, today, index
                )

                clean, errors, warnings = (
                    check_production(data)
                )

                if errors:

                    feedback = " | ".join(
                        str(error) for error in errors
                    )

                    raise ValueError(feedback)

                if title_key(clean["title"]) in {
                    title_key(t) for t in titles
                }:

                    raise ValueError(
                        "Duplicate title. "
                        "Choose a different topic."
                    )

                log(f"Model successful: {model}")
                log("Validator PASSED")

                return clean, warnings

            except GeminiAPIError as exc:

                last_error = str(exc)

                log(
                    f"{model} attempt "
                    f"{attempt}/{MAX_ATTEMPTS}: {exc}"
                )

                if exc.status in (401, 403):
                    raise

                if exc.status in (
                    400, 402, 404, 429
                ):

                    DISABLED_MODELS.add(model)

                    log(
                        f"Disabling model: {model}"
                    )

                    break

                if exc.status in (
                    500, 502, 503, 504
                ):

                    if attempt < MAX_ATTEMPTS:

                        log(
                            "Retrying in 15 seconds..."
                        )

                        time.sleep(15)

                    else:

                        DISABLED_MODELS.add(model)

                else:
                    raise

            except (RuntimeError, ValueError) as exc:

                last_error = str(exc)
                feedback = last_error

                log(
                    f"Attempt {attempt} failed: "
                    f"{last_error}"
                )

                if attempt < MAX_ATTEMPTS:
                    time.sleep(10)

        log("Switching to next available model...")

    raise RuntimeError(
        f"All available models failed: {last_error}"
    )


def save_production(data, today, index):

    folder = OUTPUT_DIR / today

    folder.mkdir(
        parents=True, exist_ok=True
    )

    filename = (
        f"short-{index:02d}-{data['id']}.json"
    )

    path = folder / filename

    if path.exists():

        raise FileExistsError(
            f"Refusing to overwrite: {path}"
        )

    path.write_text(
        json.dumps(
            data,
            indent=2,
            ensure_ascii=False
        ) + "\n",
        encoding="utf-8"
    )

    return path


def main():

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:

        log("ERROR: GEMINI_API_KEY is missing.")
        return 1

    count = DEFAULT_COUNT

    if len(sys.argv) > 1:

        try:
            count = int(sys.argv[1])

        except ValueError:

            log(
                "Usage: python factory/generate.py [1-5]"
            )

            return 1

    if not 1 <= count <= 5:

        log("Choose a number from 1 to 5.")
        return 1

    today = datetime.now(
        ZoneInfo("Asia/Baku")
    ).date().isoformat()

    titles = recent_titles()
    successful = 0

    log("=" * 50)
    log("MIXED SHORTS FACTORY V3")
    log("=" * 50)

    log(f"Date: {today}")
    log(f"Target: {count} Shorts")
    log(f"Primary model: {MODELS[0]}")
    log(f"Fallback model: {MODELS[1]}")

    for index in range(1, count + 1):

        log("")
        log(f"Generating video {index}/{count}...")

        existing = sorted(
            (OUTPUT_DIR / today).glob(
                f"short-{index:02d}-*.json"
            )
        )

        if existing:

            clean, errors, warnings = (
                load_production(existing[0])
            )

            if errors:

                log(
                    "Existing file is invalid: "
                    + " | ".join(errors)
                )

                continue

            log(f"SKIPPED: {existing[0]}")
            successful += 1
            continue

        if all(
            model in DISABLED_MODELS
            for model in MODELS
        ):

            log("STOP: All models unavailable.")
            break

        try:

            clean, warnings = generate_one(
                index, today, titles, api_key
            )

            path = save_production(
                clean, today, index
            )

            titles.append(clean["title"])
            successful += 1

            log(f"SUCCESS: {path}")
            log(f"Title: {clean['title']}")

            log(
                "Estimated duration: "
                f"{clean['estimated_seconds']}s"
            )

            for warning in warnings:

                log(f"WARNING: {warning}")

        except GeminiAPIError as exc:

            log(f"API ERROR: {exc}")
            break

        except Exception as exc:

            log(
                f"FAILED: video {index}: "
                f"{type(exc).__name__}: {exc}"
            )

        if index < count and not all(
            model in DISABLED_MODELS
            for model in MODELS
        ):
            time.sleep(15)

    log("")
    log("=" * 50)

    log(
        f"FINISHED: {successful}/{count} "
        "productions generated or already available."
    )

    log("=" * 50)

    return 0 if successful == count else 1


if __name__ == "__main__":
    sys.exit(main())
