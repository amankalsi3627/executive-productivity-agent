"""Command-line interface.

    python cli.py brief [--now 2026-09-24T08:30]
    python cli.py ask "What did I promise Raghav?" [--now ...] [--llm]
    python cli.py week                 # a brief for 8:30 AM each weekday
    python cli.py ledger [--now ...]   # JSON dump of the reconciled state
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import urllib.error
import urllib.request

from agent import answer, build_brief, build_ledger, describe_item, load_extraction, load_pack, render_brief_text
from agent.engine import fmt_when

DEFAULT_NOW = "2026-09-24T08:30"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # Windows terminals


def print_answer(a: dict) -> None:
    print(f"\n{a['title']}")
    for ln in a["lines"]:
        mark = {"bad": "!", "warn": "•"}.get(ln["tone"], "-")
        refs = f"  [{', '.join(ln['sources'])}]" if ln["sources"] else ""
        print(f"  {mark} {ln['text']}{refs}")
    print()


def llm_answer(question: str, ledger: dict) -> str | None:
    """Optional: Claude phrases the answer, using ONLY the reconciled ledger."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        print("(ANTHROPIC_API_KEY not set — using the deterministic answer)", file=sys.stderr)
        return None
    facts = {
        "items": [{"id": i["id"], "summary": describe_item(i, ledger), "type": i["type"], "status": i["status"],
                   "flags": [f"{f['text']} [{f['source']}]" for f in i["flags"]], "sources": i["sources"]}
                  for i in ledger["items"]],
        "replies_owed": [f"{r['from']} asked \"{r['text']}\" at {fmt_when(r['at'])} [{r['source']}]" for r in ledger["replies"]],
        "schedule": [f"{fmt_when(e['start'])} {e['title']} ({e['origin']}) [{','.join(e['sources'])}]" for e in ledger["schedule"]],
    }
    body = {
        "model": os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5"),
        "max_tokens": 700,
        "system": (f"You are Arjun Malhotra's executive assistant. It is {fmt_when(ledger['now'])}. "
                   "Answer ONLY from the JSON facts provided. Cite source IDs in square brackets after each claim. "
                   "Never assign an owner that the facts don't state. If the facts don't answer the question, say so. Be brief."),
        "messages": [{"role": "user", "content": f"FACTS:\n{json.dumps(facts, indent=1)}\n\nQUESTION: {question}"}],
    }
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", data=json.dumps(body).encode(), method="POST",
        headers={"content-type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01"})
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            data = json.loads(res.read())
    except urllib.error.URLError as e:
        print(f"LLM call failed ({e}) — using the deterministic answer", file=sys.stderr)
        return None
    return "\n".join(b["text"] for b in data["content"] if b["type"] == "text")


def main() -> None:
    p = argparse.ArgumentParser(description="Executive Productivity Agent")
    p.add_argument("command", choices=["brief", "ask", "week", "ledger"], nargs="?", default="brief")
    p.add_argument("question", nargs="?")
    p.add_argument("--now", default=DEFAULT_NOW, help="moment in the week, e.g. 2026-09-23T12:30")
    p.add_argument("--llm", action="store_true", help="let Claude phrase the answer from the ledger")
    args = p.parse_args()

    pack, ex = load_pack(), load_extraction()
    ledger = build_ledger(pack, ex, args.now)

    if args.command == "brief":
        print(render_brief_text(build_brief(ledger), ledger))
    elif args.command == "ask":
        if not args.question:
            p.error('usage: python cli.py ask "your question" [--now ISO] [--llm]')
        print(f"Q: {args.question}   (as of {fmt_when(ledger['now'])})")
        if args.llm:
            txt = llm_answer(args.question, ledger)
            if txt:
                print(f"\n{txt}\n")
                return
        print_answer(answer(args.question, ledger))
    elif args.command == "week":
        for d in ("21", "22", "23", "24", "25"):
            lg = build_ledger(pack, ex, f"2026-09-{d}T08:30")
            print(render_brief_text(build_brief(lg), lg))
            print("\n" + "=" * 72 + "\n")
    elif args.command == "ledger":
        out = {k: v for k, v in ledger.items() if k != "ctx"}
        print(json.dumps(out, indent=2, default=str, allow_nan=True).replace("-Infinity", '"calendar"'))


if __name__ == "__main__":
    main()
