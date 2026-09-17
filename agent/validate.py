"""Validates an extraction (from the LLM or the committed snapshot) against the source pack."""
from __future__ import annotations

import re

KINDS = {"commit", "request", "accept", "chase", "restate", "progress", "done", "ack", "deadline_notice",
         "ownership_unclear", "ownership_guess", "ownership_disclaim", "ownership_accept", "instruction", "schedule"}
ITEM_TYPES = {"mine", "waiting", "unowned", "event"}
ISO = re.compile(r"^2026-09-2[1-5]T\d\d:\d\d$")


def _norm(s: str) -> str:
    s = str(s).replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip().lower()


def validate_extraction(pack: dict, ex: dict) -> list[str]:
    errors: list[str] = []
    src = {s["id"]: s for s in pack["sources"]}
    items = {}
    for it in ex.get("items", []):
        if it.get("type") not in ITEM_TYPES:
            errors.append(f"item {it.get('id')}: bad type {it.get('type')}")
        if it.get("owner") and it["owner"] not in pack["people"]:
            errors.append(f"item {it.get('id')}: unknown owner {it['owner']}")
        items[it.get("id")] = it

    for i, m in enumerate(ex.get("mentions", [])):
        where = f"mention #{i} ({m.get('item')}/{m.get('source')})"
        s = src.get(m.get("source"))
        if not s:
            errors.append(f"{where}: unknown source")
            continue
        if m.get("item") not in items:
            errors.append(f"{where}: unknown item")
            continue
        if m.get("kind") not in KINDS:
            errors.append(f"{where}: unknown kind {m.get('kind')}")
        actor = m.get("actor")
        if actor and actor not in pack["people"]:
            errors.append(f"{where}: unknown actor {actor}")
        if not m.get("quote") or _norm(m["quote"]) not in _norm(s["text"]):
            errors.append(f"{where}: quote not found verbatim in source")
        if m.get("due") and not ISO.match(str(m["due"].get("at", ""))):
            errors.append(f"{where}: due.at must be a time inside the exercise week")
        if m.get("kind") == "schedule" and not ISO.match(str(m.get("start", ""))):
            errors.append(f"{where}: schedule needs start")
        # an email mention's actor must be its sender; a meeting/voice mention's actor must be the speaker
        if actor and s["type"] == "email" and m.get("kind") != "deadline_notice" and s["from"] != actor:
            errors.append(f"{where}: actor {actor} did not send this email")
        if actor and s["type"] in ("meeting", "voice") and s["speaker"] != actor:
            errors.append(f"{where}: actor {actor} did not say this")
    return errors
