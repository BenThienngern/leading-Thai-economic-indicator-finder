"""Lenient JSON extraction from LLM text output.

Agents are instructed to emit a single JSON value; models sometimes wrap it in
prose or ```json fences. This finds and parses the first balanced {...} or [...].
"""
from __future__ import annotations

import json
from typing import Any, Optional


def _loads(s: str) -> Any:
    """json.loads with strict=False so LITERAL newlines/tabs inside string values
    (which models routinely emit in multi-line prose) don't fail the parse."""
    return json.loads(s, strict=False)


def extract_obj(text: str) -> Optional[dict]:
    """Like extract_json but always returns a dict (or None). If the model emitted
    a single-element array wrapping the object, unwrap it — agents that expect an
    object shouldn't crash because a stray '[' appeared first."""
    v = extract_json(text)
    if isinstance(v, list):
        v = next((x for x in v if isinstance(x, dict)), None)
    return v if isinstance(v, dict) else None


def extract_json(text: str) -> Optional[Any]:
    if not text:
        return None
    s = text.strip()
    # strip code fences
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else s
        if s.endswith("```"):
            s = s[: -3]
        s = s.replace("```json", "").replace("```", "").strip()
    # fast path
    try:
        return _loads(s)
    except json.JSONDecodeError:
        pass
    # relaxed path: tolerate // and /* */ comments + trailing commas (models sometimes
    # echo the schema's comment style into their output)
    try:
        return _loads(_relax(s))
    except (json.JSONDecodeError, ValueError):
        pass
    # find first balanced object/array, trying whichever opener appears EARLIEST
    openers = sorted(((s.find(o), o, c) for o, c in (("{", "}"), ("[", "]")) if s.find(o) >= 0))
    for start, opener, closer in openers:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(s)):
            ch = s[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == opener:
                depth += 1
            elif ch == closer:
                depth -= 1
                if depth == 0:
                    frag = s[start: i + 1]
                    for candidate in (frag, _relax(frag)):
                        try:
                            return _loads(candidate)
                        except (json.JSONDecodeError, ValueError):
                            continue
                    break
    return None


def _relax(s: str) -> str:
    """Remove // and /* */ comments (outside strings) and trailing commas."""
    out = []
    i, n = 0, len(s)
    in_str = esc = False
    while i < n:
        ch = s[i]
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif ch == "/" and i + 1 < n and s[i + 1] == "/":
            while i < n and s[i] != "\n":
                i += 1
        elif ch == "/" and i + 1 < n and s[i + 1] == "*":
            i += 2
            while i + 1 < n and not (s[i] == "*" and s[i + 1] == "/"):
                i += 1
            i += 2
        else:
            out.append(ch)
            i += 1
    cleaned = "".join(out)
    # trailing commas before } or ]
    import re
    return re.sub(r",(\s*[}\]])", r"\1", cleaned)
