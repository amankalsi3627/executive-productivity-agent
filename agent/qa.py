"""Question answering over the ledger.

Deterministic by design: an answer can only contain facts the engine derived from cited sources.
(An optional LLM phrasing layer lives in cli.py and is fed this same ledger — never the raw inbox.)
"""
from __future__ import annotations

import re

from .engine import (T, build_brief, day_key, describe_item, fmt_clock, fmt_day, fmt_dur,
                     fmt_when, free_slots, find_item)

PEOPLE_ALIASES = {
    "raghav": ["raghav", "sethi", "ops"],
    "neha": ["neha", "kapoor", "marketing"],
    "divya": ["divya", "rao", "finance"],
    "priya": ["priya", "nair", "meridian"],
    "facilities": ["facilities"],
}
DAY_WORDS = {"monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "wednesday": 2, "wed": 2,
             "thursday": 3, "thu": 3, "friday": 4, "fri": 4}
WEEK_START_DAY = day_key(T("2026-09-21"))

SUGGESTED = [
    "What needs action today?",
    "What did I promise Raghav?",
    "What am I waiting on?",
    "What is overdue?",
    "Who owns the Mumbai lease?",
    "Any calendar conflicts?",
    "Who do I need to reply to?",
    "What changed on the vendor list?",
    "Do I still owe Priya a time?",
    "When am I free tomorrow?",
]


def _has(pattern: str, q: str) -> bool:
    return re.search(pattern, q) is not None


def _person(q: str) -> str | None:
    for pid, aliases in PEOPLE_ALIASES.items():
        if any(_has(rf"\b{a}\b", q) for a in aliases):
            return pid
    return None


def _day(q: str, ledger: dict) -> int | None:
    today = day_key(ledger["now"])
    if _has(r"\btomorrow\b", q):
        return today + 1
    if _has(r"\btoday\b", q):
        return today
    for w, off in DAY_WORDS.items():
        if _has(rf"\b{w}\b", q):
            return WEEK_START_DAY + off
    return None


def _topic_items(q: str, ledger: dict) -> list[dict]:
    scored = [(i, sum(1 for k in i["keywords"] if k in q)) for i in ledger["items"]]
    scored = [x for x in scored if x[1] > 0]
    if not scored:
        return []
    top = max(s for _, s in scored)
    return [i for i, s in scored if s == top]


def line(text: str, sources=None, tone: str | None = None) -> dict:
    if sources is None:
        sources = []
    elif isinstance(sources, str):
        sources = [sources]
    return {"text": text, "sources": [s for s in sources if s], "tone": tone}


def _item_line(i: dict, ledger: dict) -> dict:
    tone = "bad" if i["status"] == "overdue" else "good" if i["status"] == "done" else None
    return line(describe_item(i, ledger), i["sources"], tone)


def _flag_lines(i: dict) -> list[dict]:
    return [line(f["text"], f["source"], "muted" if f["kind"] == "stale" else "warn") for f in i["flags"]]


def _history_lines(i: dict, max_n: int) -> list[dict]:
    h = i["history"][-max_n:]
    skipped = len(i["history"]) - len(h)
    lines = [line(f"{'Calendar' if x['t'] == float('-inf') else fmt_when(x['t'])} — {x['text']}", x["source"], "muted") for x in h]
    if skipped > 0:
        lines.insert(0, line(f"…{skipped} earlier update{'s' if skipped > 1 else ''}", [], "muted"))
    return lines


def _event_lines(ledger: dict, item_id: str) -> list[dict]:
    e = find_item(ledger, item_id)
    if not e:
        return []
    status = {"calendar": "on your calendar, not yet confirmed with the other side",
              "proposed": "proposed, awaiting reply", "confirmed": "confirmed by both sides",
              "agreed": "agreed by email"}.get(e["status"], e["status"])
    cal = "" if e["on_user_cal"] else "; not on your calendar"
    lines = [line(f"{e['title']}: {fmt_when(e['start'])}–{fmt_clock(e['end'])} — {status}{cal}", e["sources"],
                  "muted" if e["end"] < ledger["now"] else None)]
    return lines + [line(f["text"], f["source"], "bad") for f in e["flags"]]


def _out(intent: str, title: str, lines: list[dict], empty_text: str) -> dict:
    return {"intent": intent, "title": title, "lines": lines or [line(empty_text, [], "muted")], "grounded": True}


def answer(question: str, ledger: dict) -> dict:
    q = question.lower().replace("’", "'")
    q = " " + re.sub(r"[^a-z0-9' ]+", " ", q) + " "
    now, ctx, items = ledger["now"], ledger["ctx"], ledger["items"]
    brief = build_brief(ledger)
    person = _person(q)
    is_open = lambda i: i["status"] != "done"  # noqa: E731

    # 1. promises to a person
    if person and _has(r"\b(promis|owe|commit|told|said i|send)", q):
        lines = []
        for i in (x for x in items if x["type"] == "mine" and x["to"] == person):
            lines += [_item_line(i, ledger)] + _flag_lines(i) + _history_lines(i, 4)
        for r in (r for r in ledger["replies"] if r["from"] == person):
            lines.append(line(f"Unanswered question from {ctx.name(person)} ({fmt_when(r['at'])}): \"{r['text']}\"", r["source"], "warn"))
        for e in (x for x in items if x["type"] == "event" and person in x["with"]):
            lines += _event_lines(ledger, e["id"])
        return _out("promises", f"What you promised {ctx.name(person)}", lines,
                    f"I can't find any commitment from you to {ctx.name(person)} in the sources up to {fmt_when(now)}.")

    # 2. today / now
    if _has(r"\b(today|now|this morning|right now|priorit|focus|first)\b", q) and \
            _has(r"\b(action|do|need|needs|todo|to do|priorit|focus|first|attention|handle)\b", q):
        lines = []
        for a in brief["attention"]:
            suffix = f" — {a['item']['title']}" if a["item"] else ""
            lines.append(line(a["why"] + suffix, a["cite"], "bad" if a["level"] == 1 else "warn"))
        for r in brief["replies"]:
            others = f" — {', '.join(ctx.name(x) for x in r['others_replied'])} answered, you haven't" if r["others_replied"] else ""
            lines.append(line(f"Reply to {ctx.name(r['from'])} — \"{r['text']}\" (waiting {fmt_dur(r['waiting'])}){others}", r["source"], "warn"))
        att_ids = {a["item"]["id"] for a in brief["attention"] if a["item"]}
        lines += [_item_line(i, ledger) for i in brief["mine"] if i["id"] not in att_ids]
        for e in brief["schedule_today"]:
            if e["end"] > now:
                origin = f" ({e['origin'].lower()})" if e["missing_from_cal"] else ""
                lines.append(line(f"{fmt_clock(e['start'])}–{fmt_clock(e['end'])} {e['title']}{origin}", e["sources"], "muted"))
        return _out("today", f"What needs you on {fmt_day(now)}", lines, "Nothing needs action from you right now.")

    # 3. waiting on others
    if _has(r"\b(waiting|owes me|owe me|pending from|expect|chas)", q):
        its = [i for i in items if i["type"] == "waiting" and (not person or i["owner"] == person)]
        lines = []
        for i in (i for i in its if is_open(i)):
            lines += [_item_line(i, ledger)] + _flag_lines(i)
        for i in (i for i in its if not is_open(i)):
            lines.append(line(f"Already received: {i['title']} from {ctx.name(i['owner'])}, {fmt_when(i['done']['t'])}", i["done"]["source"], "good"))
        for b in (i for i in items if i["status"] == "blocked"):
            lines.append(line(f"Blocked until then: {b['title']}", b["sources"], "muted"))
        title = f"Waiting on {ctx.name(person)}" if person else "Waiting on others"
        return _out("waiting", title, lines, "Nobody owes you anything right now.")

    # 4. ownership
    if _has(r"\b(own\b|owns|owner|unowned|unassigned|who is handling|who's handling|whose|responsib|sign off|signing)", q):
        lines = []
        for i in (i for i in items if i["type"] == "unowned"):
            lines += [_item_line(i, ledger)] + _flag_lines(i)
            guesses: dict[tuple, dict] = {}
            for c in i["ownership"]["candidates"]:
                g = guesses.setdefault((c["by"], c["who"]), {**c, "sources": []})
                g["sources"].append(c["source"])
            for c in guesses.values():
                lines.append(line(f"{ctx.name(c['by'])} suggested {ctx.name(c['who'], False)} — a guess, never confirmed by {ctx.name(c['who'], False)}", c["sources"], "muted"))
            for d in i["ownership"]["disclaimers"]:
                text = "You said you don't think it's yours" if d["who"] == ctx.user else f"{ctx.name(d['who'])} said it isn't theirs"
                lines.append(line(text, d["source"], "muted"))
            if is_open(i):
                fac = next((e for e in ledger["schedule"] if "facilities" in e["title"].lower() and e["start"] > now), None)
                if fac:
                    lines.append(line(f"Suggested next step (your call): raise it at {fac['title']}, {fmt_when(fac['start'])} — before the deadline. I haven't assigned it to anyone.", fac["source"]))
        return _out("ownership", "Unclear ownership", lines, "Nothing is currently without an owner.")

    # 5. overdue / slipped
    if _has(r"\b(overdue|late\b|behind|slip|missed|past due)", q):
        lines = []
        for i in items:
            if i["status"] in ("overdue", "lapsed") or (is_open(i) and i.get("missed")):
                lines += [_item_line(i, ledger)] + _flag_lines(i)
        return _out("overdue", "Overdue or slipped", lines, f"Nothing is overdue as of {fmt_when(now)}.")

    # 6. conflicts
    if _has(r"\b(conflict|clash|double|overlap)", q):
        lines = [line(f"{fmt_when(c['start'])}: \"{c['a']['title']}\" ({c['a']['origin'].lower()}) overlaps \"{c['b']['title']}\" ({c['b']['origin'].lower()})",
                      c["a"]["sources"] + c["b"]["sources"], "bad" if c["end"] > now else "muted")
                 for c in ledger["conflicts"]]
        for m in (e for e in ledger["schedule"] if e["missing_from_cal"] and e["end"] > now):
            why = " (agreed by email / on the other person's calendar)" if m["origin"] == "Not on your calendar" else f" ({m['origin'].lower()})"
            lines.append(line(f"{fmt_when(m['start'])} \"{m['title']}\" is not on your calendar{why}", m["sources"], "warn"))
        lines += [line(n["text"], n["source"], "warn") for n in ledger["data_notes"] if n["source"] == "E2-4"]
        return _out("conflicts", "Calendar conflicts", lines, "No overlapping meetings this week.")

    # 7. replies
    if _has(r"\b(repl|respond|answer|unanswered|get back)", q):
        reps = [r for r in ledger["replies"] if not person or r["from"] == person]
        lines = [line(f"{ctx.name(r['from'])} — {r['subject']}: \"{r['text']}\" ({fmt_when(r['at'])}, waiting {fmt_dur(r['waiting'])})", r["source"], "warn") for r in reps]
        return _out("replies", "Emails waiting for your reply", lines, "No unanswered questions in your inbox threads.")

    # 8. free time
    if _has(r"\b(free\b|availab|gap|slot)", q):
        day = _day(q, ledger)
        day = day_key(now) if day is None else day
        lines = [line(f"{fmt_clock(a)}–{fmt_clock(b)}") for a, b in free_slots(ledger, day)]
        return _out("free", f"Your open time on {fmt_day(day * 1440)} (9 AM–6 PM)", lines, f"No free time left on {fmt_day(day * 1440)}.")

    # 9. schedule
    if _has(r"\b(calendar|schedul|meeting|agenda)", q):
        day = _day(q, ledger)
        evs = [e for e in ledger["schedule"] if (e["end"] > now if day is None else day_key(e["start"]) == day)]
        lines = []
        for e in evs:
            status = f" [{e['status']}]" if e["status"] and e["status"] != "calendar" else ""
            origin = f" ({e['origin'].lower()})" if e["missing_from_cal"] else ""
            lines.append(line(f"{fmt_when(e['start'])}–{fmt_clock(e['end'])} {e['title']}{status}{origin}", e["sources"], "warn" if e["missing_from_cal"] else None))
        title = "Coming up" if day is None else f"Schedule for {fmt_day(day * 1440)}"
        return _out("schedule", title, lines, "Nothing scheduled.")

    # 10. deadlines
    if _has(r"\b(deadline|due\b|this week|by friday|week\b)", q):
        day = _day(q, ledger)
        its = [i for i in items if i["type"] != "event" and is_open(i) and i["due"]]
        if day is not None:
            its = [i for i in its if day_key(i["due"]["t"]) == day]
        its.sort(key=lambda i: i["due"]["t"])
        title = "Open deadlines" if day is None else f"Due {fmt_day(day * 1440)}"
        return _out("deadlines", title, [_item_line(i, ledger) for i in its], "No open deadlines.")

    # 11. a specific topic
    topic = _topic_items(q, ledger)
    if topic:
        lines = []
        want_all = _has(r"\b(change|changed|history|timeline|happen|update)\b", q)
        for i in topic:
            if i["type"] == "event":
                lines += _event_lines(ledger, i["id"])
                continue
            lines += [_item_line(i, ledger)] + _flag_lines(i) + _history_lines(i, 99 if want_all else 5)
        return _out("topic", " / ".join(t["title"] for t in topic), lines, "")
    if person:
        its = [i for i in items if i.get("owner") == person or i.get("to") == person or person in i.get("with", [])]
        lines = [_item_line(i, ledger) for i in its]
        lines += [line(f"Unanswered: \"{r['text']}\"", r["source"], "warn") for r in ledger["replies"] if r["from"] == person]
        return _out("person", f"Everything involving {ctx.name(person)}", lines, f"Nothing involving {ctx.name(person)} yet.")

    # 12. brief
    if _has(r"\b(brief|summar|overview|status)", q):
        c = brief["counts"]
        lines = [line(f"{c['attention']} need attention, {c['mine']} open actions of yours, {c['replies']} replies owed, "
                      f"{c['waiting']} waiting on others, {c['unowned']} without an owner.")]
        lines += [line(a["why"] + (f" — {a['item']['title']}" if a["item"] else ""), a["cite"], "warn") for a in brief["attention"]]
        return _out("brief", f"Brief for {brief['now_label']}", lines, "")

    return {
        "intent": "unknown", "title": "I can't answer that from the sources", "grounded": False,
        "lines": [line("I only answer from the meeting transcript, emails, calendars and your voice notes. Try one of these:", [], "muted")]
                 + [line(s, [], "suggest") for s in SUGGESTED[:5]],
    }
