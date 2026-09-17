"""Loads the source pack and the extraction snapshot from data/."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def load_pack() -> dict:
    return json.loads((DATA / "sources.json").read_text(encoding="utf-8"))


def load_extraction(name: str = "mentions.json") -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))
