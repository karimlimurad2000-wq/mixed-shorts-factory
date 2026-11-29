"""
Mixed Shorts Factory - production file validator.

Checks a production JSON file and explains every problem in plain English.
Other factory scripts call load_production() to get a checked file with
all optional settings filled in with defaults.

Usage:
    python factory/validate.py                 (checks every file in productions/)
    python factory/validate.py path/to/file.json
"""

import json
import os
import re
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Allowed values (the "schema")
# ---------------------------------------------------------------------------
SCHEMA_VERSION = 1
VOICES = {"female", "male"}
THEMES = {"dark", "light", "neon", "warm"}
GENERATED_STYLES = {"gradient", "particles", "grid", "waves"}
STICKMAN_ACTIONS = {"idle", "walk", "wave", "point", "think", "jump", "celebrate", "shrug"}
POSITIONS = {"left", "center", "right"}
MOTION_TEMPLATES = {"title", "big_number", "list", "compare", "quote"}
SFX = {"none", "whoosh", "pop", "ding", "click"}
TRANSITIONS = {"cut", "fade", "slide", "zoom"}

MIN_SCENES, MAX_SCENES = 3, 12
MAX_NARRATION_CHARS = 400
MAX_HEADLINE_CHARS = 40
MAX_MOTION_TEXT_CHARS = 60
WORDS_PER_SECOND = 2.6      # typical Piper speaking speed
PAUSE_PER_SCENE = 0.3       # seconds of breathing room per scene
MIN_SECONDS, MAX_SECONDS = 30, 60

ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{1,58}[a-z0-9]$")
COLOR_PATTERN = re.compile(r"^#[0-9A-Fa-f]{6}$")
SMART_CHARS = {"\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'"}


# ---------------------------------------------------------------------------
# Reading the file
# ---------------------------------------------------------------------------
def _explain_json_error(text, err):
    """Turn a Python JSON error into a friendly message."""
    lines = text.splitlines()
    line_text = lines[err.lineno - 1].strip() if 0 < err.lineno <= len(lines) else ""
    msg = f"The file is not valid JSON (line {err.lineno}, column {err.colno}): {err.msg}."
    if line_text:
        msg += f"\n    Problem line: {line_text[:120]}"
    if any(c in text for c in ("\u201c", "\u201d")):
        msg += ("\n    HINT: the file contains curly \"smart quotes\" (\u201c \u201d). "
                "JSON needs straight quotes (\"). Your keyboard may have changed them.")
    before = text[:err.pos].rstrip()
    after = text[err.pos:].lstrip()
    if "trailing comma" in err.msg or (before.endswith(",") and after[:1] in ("}", "]")):
        msg += "\n    HINT: there is an extra comma before a closing } or ]. Remove it."
    elif "Expecting ',' delimiter" in err.msg:
        msg += "\n    HINT: a comma is missing at the end of the previous line."
    return msg


def read_json(path):
    """Return (data, error_message)."""
    try:
        raw = Path(path).read_bytes()
    except OSError as e:
        return None, f"Cannot open the file: {e}"
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None, "The file is not UTF-8 text. Re-create it in the GitHub editor."
    if not text.strip():
        return None, "The file is empty."
    try:
        return json.loads(text), None
    except json.JSONDecodeError as e:
        return None, _explain_json_error(text, e)


# ---------------------------------------------------------------------------
# Checking helpers
# ---------------------------------------------------------------------------
def _text(obj, key, where, errors, required=True, max_len=None):
    value = obj.get(key)
    if value is None:
        if required:
            errors.append(f"{where}: \"{key}\" is missing.")
        return None
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{where}: \"{key}\" must be non-empty text.")
        return None
    if max_len and len(value) > max_len:
        errors.append(f"{where}: \"{key}\" is {len(value)} characters; the limit is {max_len}.")
    return value.strip()


def _describe_type(value):
    """Plain-English name for a JSON value's type."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true/false"
    if isinstance(value, (int, float)):
        return "a number"
    if isinstance(value, list):
        return "a list [ ... ]"
    if isinstance(value, dict):
        return "an object { ... }"
    return "an unsupported value"


def _choice(obj, key, allowed, default, where, errors):
    """Return obj[key] if it is one of the allowed texts, else report and use default.

    Only strings are compared against the allowed set, so lists, objects,
    numbers, true/false and null can never crash the check.
    """
    value = obj.get(key, default)
    options = ", ".join(sorted(allowed))
    if isinstance(value, str):
        if value in allowed:
            return value
        shown = value if len(value) <= 40 else value[:40] + "..."
        errors.append(f"{where}: \"{key}\" is \"{shown}\". Allowed values: {options}.")
    else:
        errors.append(f"{where}: \"{key}\" must be text, but it is {_describe_type(value)}. "
                      f"Allowed values: {options}.")
    return default


def _number(obj, key, default, low, high, where, errors):
    value = obj.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        errors.append(f"{where}: \"{key}\" must be a number from {low} to {high}.")
        return default
    return value


def _check_background(scene, where, errors):
    bg = scene.get("background", {"type": "generated", "style": "gradient"})
    if not isinstance(bg, dict):
        errors.append(f"{where}: \"background\" must be an object like {{\"type\": \"generated\"}}.")
        return {"type": "generated", "style": "gradient"}
    kind = _choice(bg, "type", {"stock", "generated"}, "generated", f"{where} background", errors)
    style = _choice(bg, "style", GENERATED_STYLES, "gradient", f"{where} background", errors)
    result = {"type": kind, "style": style}
    if kind == "stock":
        result["query"] = _text(bg, "query", f"{where} background", errors, max_len=80)
    return result


def _check_foreground(scene, where, errors):
    fg = scene.get("foreground", {"type": "none"})
    w = f"{where} foreground"
    if not isinstance(fg, dict):
        errors.append(f"{w}: must be an object like {{\"type\": \"none\"}}.")
        return {"type": "none"}
    kind = _choice(fg, "type", {"stickman", "motion", "none"}, "none", w, errors)
    if kind == "stickman":
        return {"type": kind,
                "action": _choice(fg, "action", STICKMAN_ACTIONS, "idle", w, errors),
                "position": _choice(fg, "position", POSITIONS, "center", w, errors)}
    if kind == "motion":
        template = _choice(fg, "template", MOTION_TEMPLATES, "title", w, errors)
        result = {"type": kind, "template": template}
        if template == "compare":
            result["left"] = _text(fg, "left", w, errors, max_len=MAX_MOTION_TEXT_CHARS)
            result["right"] = _text(fg, "right", w, errors, max_len=MAX_MOTION_TEXT_CHARS)
        elif template == "list":
            items = fg.get("items")
            if (not isinstance(items, list) or not 2 <= len(items) <= 5
                    or not all(isinstance(i, str) and i.strip() for i in items)):
                errors.append(f"{w}: \"items\" must be a list of 2 to 5 short texts.")
                items = []
            result["items"] = [i.strip()[:MAX_MOTION_TEXT_CHARS] for i in items]
            result["text"] = _text(fg, "text", w, errors, required=False, max_len=MAX_MOTION_TEXT_CHARS)
        else:
            result["text"] = _text(fg, "text", w, errors, max_len=MAX_MOTION_TEXT_CHARS)
        result["subtext"] = _text(fg, "subtext", w, errors, required=False,
                                  max_len=MAX_MOTION_TEXT_CHARS)
        return result
    return {"type": "none"}


# ---------------------------------------------------------------------------
# Main check
# ---------------------------------------------------------------------------
def check_production(data):
    """Return (clean_data, errors, warnings). clean_data has defaults filled in."""
    errors, warnings = [], []
    if not isinstance(data, dict):
        return None, ["The file must start with { and end with }."], warnings

    # bool is a subclass of int in Python (True == 1), and 1.0 == 1, so the
    # type is checked explicitly: only a real whole number is accepted.
    version = data.get("schema_version")
    if isinstance(version, bool) or not isinstance(version, int):
        if "schema_version" not in data:
            found = "missing"
        elif isinstance(version, float):
            found = f"the decimal number {version}"
        elif isinstance(version, str):
            found = f"the text \"{version[:20]}\""
        else:
            found = _describe_type(version)
        errors.append(f"\"schema_version\" must be the whole number {SCHEMA_VERSION} "
                      f"(no quotes, no decimal point), but it is {found}.")
    elif version != SCHEMA_VERSION:
        errors.append(f"\"schema_version\" is {version}, but this factory only "
                      f"understands version {SCHEMA_VERSION}.")

    pid = data.get("id")
    if not isinstance(pid, str) or not ID_PATTERN.match(pid):
        errors.append("\"id\" must be 3-60 characters: lowercase letters, numbers and dashes "
                      "(example: \"why-cats-purr\").")

    clean = {
        "schema_version": SCHEMA_VERSION,
        "id": pid,
        "title": _text(data, "title", "Top level", errors, max_len=100),
        "voice": _choice(data, "voice", VOICES, "female", "Top level", errors),
    }

    style = data.get("style", {})
    if not isinstance(style, dict):
        errors.append("\"style\" must be an object.")
        style = {}
    accent = style.get("accent_color", "#E94560")
    if not isinstance(accent, str) or not COLOR_PATTERN.match(accent):
        errors.append("style: \"accent_color\" must look like \"#E94560\".")
        accent = "#E94560"
    clean["style"] = {"theme": _choice(style, "theme", THEMES, "dark", "style", errors),
                      "accent_color": accent.upper()}

    music = data.get("music", {})
    if not isinstance(music, dict):
        errors.append("\"music\" must be an object.")
        music = {}
    track = music.get("track", "auto")
    if not isinstance(track, str) or not track.strip():
        errors.append("music: \"track\" must be \"auto\", \"none\" or a file name.")
        track = "auto"
    clean["music"] = {"track": track.strip(),
                      "volume": _number(music, "volume", 0.12, 0.0, 0.5, "music", errors)}

    scenes = data.get("scenes")
    if not isinstance(scenes, list):
        errors.append("\"scenes\" is missing or is not a list [ ... ].")
        scenes = []
    elif not MIN_SCENES <= len(scenes) <= MAX_SCENES:
        errors.append(f"There are {len(scenes)} scenes; use {MIN_SCENES} to {MAX_SCENES}.")

    clean_scenes, total_words = [], 0
    for n, scene in enumerate(scenes, start=1):
        where = f"Scene {n}"
        if not isinstance(scene, dict):
            errors.append(f"{where}: must be an object {{ ... }}.")
            continue
        narration = _text(scene, "narration", where, errors, max_len=MAX_NARRATION_CHARS)
        if narration:
            total_words += len(narration.split())
            if any(c in narration for c in SMART_CHARS):
                warnings.append(f"{where}: curly quotes in narration were made straight.")
                for bad, good in SMART_CHARS.items():
                    narration = narration.replace(bad, good)
        clean_scenes.append({
            "number": n,
            "narration": narration,
            "headline": _text(scene, "headline", where, errors, required=False,
                              max_len=MAX_HEADLINE_CHARS),
            "background": _check_background(scene, where, errors),
            "foreground": _check_foreground(scene, where, errors),
            "sfx": _choice(scene, "sfx", SFX, "none", where, errors),
            "transition": _choice(scene, "transition", TRANSITIONS, "cut", where, errors),
        })
    clean["scenes"] = clean_scenes

    estimate = round(total_words / WORDS_PER_SECOND + PAUSE_PER_SCENE * len(clean_scenes), 1)
    clean["estimated_seconds"] = estimate
    if clean_scenes:
        if estimate > MAX_SECONDS + 10:
            errors.append(f"Narration is about {estimate}s long ({total_words} words). "
                          f"Shorts must be under {MAX_SECONDS}s: cut about "
                          f"{int((estimate - MAX_SECONDS) * WORDS_PER_SECOND)} words.")
        elif estimate > MAX_SECONDS:
            warnings.append(f"Estimated length {estimate}s is over {MAX_SECONDS}s. "
                            f"The exact length is checked after the voice is made.")
        elif estimate < MIN_SECONDS:
            warnings.append(f"Estimated length {estimate}s is under {MIN_SECONDS}s "
                            f"({total_words} words). Consider adding a sentence or two.")

    meta = data.get("metadata", {})
    clean["metadata"] = meta if isinstance(meta, dict) else {}
    if not isinstance(meta, dict):
        warnings.append("\"metadata\" is not an object and was ignored.")

    return (None if errors else clean), errors, warnings


def load_production(path):
    """Read and check a file. Returns (clean_data, errors, warnings)."""
    data, read_error = read_json(path)
    if read_error:
        return None, [read_error], []
    return check_production(data)


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------
def _write_summary(lines):
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


def main(argv):
    paths = [Path(p) for p in argv] or sorted(Path("productions").rglob("*.json"))
    if not paths:
        print("No production files found in productions/.")
        return 0

    failed = 0
    report = ["## Production file check", ""]
    for path in paths:
        clean, errors, warnings = load_production(path)
        if errors:
            failed += 1
            print(f"\nFAILED: {path}")
            report.append(f"### \u274c {path}")
            for e in errors:
                print(f"  - {e}")
                report.append(f"- {e}")
        else:
            print(f"\nOK: {path} ({len(clean['scenes'])} scenes, "
                  f"about {clean['estimated_seconds']}s)")
            report.append(f"### \u2705 {path}  \n{len(clean['scenes'])} scenes, "
                          f"about {clean['estimated_seconds']} seconds")
        for w in warnings:
            print(f"  warning: {w}")
            report.append(f"- \u26a0\ufe0f {w}")
        report.append("")

    print(f"\n{len(paths) - failed} of {len(paths)} file(s) passed.")
    report.append(f"**{len(paths) - failed} of {len(paths)} file(s) passed.**")
    _write_summary(report)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
