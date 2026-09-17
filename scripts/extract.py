"""Re-runs the extraction step with Claude and checks it against the committed snapshot.

    set ANTHROPIC_API_KEY=...            (Windows)   /   export ANTHROPIC_API_KEY=...   (Mac/Linux)
    python scripts/extract.py             -> writes data/mentions.llm.json
    python scripts/extract.py --dry-run   -> prints the prompt only
    python scripts/extract.py --use       -> also replaces data/mentions.json if valid

The engine never trusts this output blindly: validate_extraction() rejects any mention whose
quote is not verbatim in its cited source, or whose actor did not write/say it.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import build_ledger, load_extraction, load_pack, validate_extraction  # noqa: E402
from agent.data import DATA  # noqa: E402

SYSTEM = (Path(__file__).with_name("extraction_prompt.txt")).read_text(encoding="utf-8")


def user_prompt(pack: dict) -> str:
    blocks = []
    for s in pack["sources"]:
        if s["type"] == "email":
            meta = f"{s['at']} from={s['from']} to={','.join(s['to'])} subject=\"{s['subject']}\""
        elif s["type"] == "calendar":
            meta = f"calendar owner={s['owner']} {s['start']}..{s['end']}"
        else:
            meta = f"{s['at']} {s['type']} speaker={s['speaker']}"
        blocks.append(f"[{s['id']}] {meta}\n{s['text']}")
    people = "; ".join(f"{k}={v['name']} ({v['role']})" for k, v in pack["people"].items())
    return f"PEOPLE: {people}\n\nSOURCES:\n" + "\n\n".join(blocks)


def call_claude(messages: list[dict]) -> str:
    body = {"model": os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5"), "max_tokens": 16000,
            "system": SYSTEM, "messages": messages}
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", data=json.dumps(body).encode(), method="POST",
        headers={"content-type": "application/json", "x-api-key": os.environ["ANTHROPIC_API_KEY"],
                 "anthropic-version": "2023-06-01"})
    with urllib.request.urlopen(req, timeout=300) as res:
        data = json.loads(res.read())
    return "".join(b["text"] for b in data["content"] if b["type"] == "text")


def parse(txt: str) -> dict:
    return json.loads(re.sub(r"```json|```", "", txt).strip())


def summarise(pack: dict, ex: dict) -> list[str]:
    lg = build_ledger(pack, ex, "2026-09-24T08:30")
    return sorted(f"{i['type']}:{i['status']}:{i['owner'] or 'UNOWNED'}" for i in lg["items"] if i["type"] != "event")


def main() -> None:
    pack, snapshot = load_pack(), load_extraction()
    if "--dry-run" in sys.argv:
        print(SYSTEM + "\n\n" + user_prompt(pack))
        return
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Set ANTHROPIC_API_KEY to run live extraction (or use --dry-run to see the prompt).")

    messages = [{"role": "user", "content": user_prompt(pack)}]
    out, errors = None, []
    for attempt in (1, 2):
        txt = call_claude(messages)
        try:
            out = parse(txt)
            errors = validate_extraction(pack, out)
        except (json.JSONDecodeError, AttributeError) as e:
            errors = [f"invalid JSON: {e}"]
        print(f"attempt {attempt}: {len(errors)} validation error(s)")
        if not errors:
            break
        messages += [{"role": "assistant", "content": txt},
                     {"role": "user", "content": "Fix these problems and return the full corrected JSON only:\n- " + "\n- ".join(errors)}]
    if out is None:
        sys.exit(1)

    # drop anything still ungrounded rather than trusting it
    if errors:
        bad = {int(m.group(1)) for e in errors if (m := re.search(r"mention #(\d+)", e))}
        out["mentions"] = [m for i, m in enumerate(out["mentions"]) if i not in bad]
        print(f"dropped {len(bad)} ungrounded mention(s)")

    out["meta"] = {"producer": f"live extraction {datetime.now().isoformat(timespec='seconds')}"}
    (DATA / "mentions.llm.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"wrote data/mentions.llm.json — {len(out['items'])} items, {len(out['mentions'])} mentions "
          f"(snapshot: {len(snapshot['items'])} / {len(snapshot['mentions'])})")
    print("snapshot conclusions:", summarise(pack, snapshot))
    print("live conclusions:    ", summarise(pack, out))
    if "--use" in sys.argv and not validate_extraction(pack, out):
        (DATA / "mentions.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
        print("data/mentions.json replaced with the live extraction.")


if __name__ == "__main__":
    main()
