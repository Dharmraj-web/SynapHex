import json
import re
from typing import TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)

_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)
_TRAILING_COMMA_RE = re.compile(r",(\s*[}\]])")


def strip_markdown_fences(raw_text: str) -> str:
    """Remove surrounding markdown code fences if present."""
    cleaned = raw_text.strip()
    if not cleaned:
        return ""
    match = _FENCE_RE.search(cleaned)
    if match:
        return match.group(1).strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return cleaned


def extract_json_substring(text: str) -> str:
    """Extract the outermost JSON object or array substring from noisy text."""
    cleaned = strip_markdown_fences(text)
    if not cleaned:
        return ""
    obj_idx = cleaned.find("{")
    arr_idx = cleaned.find("[")
    if obj_idx == -1 and arr_idx == -1:
        return cleaned
    if obj_idx == -1:
        start = arr_idx
    elif arr_idx == -1:
        start = obj_idx
    else:
        start = min(obj_idx, arr_idx)
    return cleaned[start:].strip()


def repair_truncated_json(raw_text: str) -> str:
    """Attempt deterministic repair of truncated or slightly malformed JSON."""
    text = extract_json_substring(raw_text)
    if not text:
        return ""

    # Remove trailing commas before closing brackets/braces
    text = _TRAILING_COMMA_RE.sub(r"\1", text)

    # Walk the string tracking open delimiters and string state
    stack: list[str] = []
    in_string = False
    escaped = False
    last_safe_idx = len(text)

    for idx, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if in_string:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue

        if ch == '"':
            in_string = True
        elif ch == "{":
            stack.append("}")
        elif ch == "[":
            stack.append("]")
        elif ch in ("}", "]"):
            if stack and stack[-1] == ch:
                stack.pop()
            if not stack:
                # Found balanced top-level end
                return _TRAILING_COMMA_RE.sub(r"\1", text[: idx + 1])

    candidate = text[:last_safe_idx]
    if escaped:
        candidate = candidate[:-1]
    if in_string:
        candidate += '"'

    # Trim dangling key/value separators after closing an incomplete string
    stripped = candidate.rstrip()
    if stripped.endswith(":"):
        candidate = stripped + " null"
    elif stripped.endswith(","):
        candidate = stripped[:-1]

    # Remove trailing dangling object key without colon/value (e.g. `{"a": 1, "b"`)
    dangling_key = re.search(r',\s*"[^"]*"\s*$', candidate)
    if dangling_key and stack and stack[-1] == "}":
        candidate = candidate[: dangling_key.start()]

    candidate = _TRAILING_COMMA_RE.sub(r"\1", candidate)
    while stack:
        candidate += stack.pop()
    return candidate


def parse_and_validate_json(
    raw_text: str,
    response_schema: type[T],
) -> tuple[T, bool]:
    """Validate JSON against Pydantic schema, applying deterministic repair if needed.

    Returns (validated_model, was_repaired).
    """
    cleaned = strip_markdown_fences(raw_text)
    if not cleaned:
        raise ValueError("Empty JSON response received from LLM.")

    # 1. Strict fast-path
    try:
        return response_schema.model_validate_json(cleaned), False
    except (ValidationError, ValueError):
        pass

    # 2. Substring extraction (handles leading/trailing prose)
    extracted = extract_json_substring(cleaned)
    if extracted and extracted != cleaned:
        try:
            return response_schema.model_validate_json(extracted), True
        except (ValidationError, ValueError):
            pass

    # 3. Deterministic truncation/comma repair
    repaired = repair_truncated_json(cleaned)
    if repaired:
        try:
            payload = json.loads(repaired)
            return response_schema.model_validate(payload), True
        except (json.JSONDecodeError, ValidationError, ValueError):
            pass

    # Raise original Pydantic ValidationError for upstream retry diagnostics
    return response_schema.model_validate_json(cleaned), False
