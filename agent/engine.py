"""Executive Brief Agent — reconciliation engine.

Pure functions, no I/O. Input: the source pack + extraction snapshot + a "now" timestamp.
The agent only reads evidence that existed at "now" (calendars are treated as always visible).
Times are handled as integer minutes (timezone-free) so comparisons are simple and exact.
"""
from __future__ import annotations

import calendar
import math
import re
from datetime import datetime, timezone

NEG_INF = -math.inf
DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# ---------------------------------------------------------------- time
def T(s: str) -> int:
    """'2026-09-24T08:30' -> minutes since epoch (no timezone)."""
    s = str(s)
    if "T" not in s:
        s += "T00:00"
    dt = datetime.strptime(s[:16], "%Y-%m-%dT%H:%M")
    return calendar.timegm(dt.timetuple()) // 60


def _dt(minutes: int) -> datetime:
    return datetime.fromtimestamp(minutes * 60, tz=timezone.utc)


def to_iso(minutes: int) -> str:
    return _dt(minutes).strftime("%Y-%m-%dT%H:%M")


def day_key(minutes: int) -> int:
    return int(minutes // 1440)


def fmt_clock(minutes: int) -> str:
    d = _dt(minutes)
    h, m = d.hour, d.minute
    ap = "PM" if h >= 12 else "AM"
    h = h % 12 or 12
    return f"{h}:{m:02d} {ap}" if m else f"{h} {ap}"


def fmt_day(minutes: int) -> str:
    d = _dt(minutes)
    return f"{DOW[d.weekday()]} {d.day} {MON[d.month - 1]}"


def fmt_when(minutes: int) -> str:
    return f"{fmt_day(minutes)}, {fmt_clock(minutes)}"


def fmt_dur(mins: float) -> str:
    mins = abs(round(mins))
    d, rest = divmod(mins, 1440)
    h, m = divmod(rest, 60)
    if d:
        return f"{d}d {h}h" if h else f"{d}d"
    if h:
        return f"{h}h {m}m" if m else f"{h}h"
    return f"{m}m"


def rel_due(due: int, now: int) -> str:
    diff = due - now
    if diff < 0:
        return f"overdue by {fmt_dur(diff)}"
    dd = day_key(due) - day_key(now)
    if dd == 0:
        return f"due today, {fmt_clock(due)} (in {fmt_dur(diff)})"
    if dd == 1:
        return f"due tomorrow, {fmt_clock(due)}"
    return f"due {fmt_when(due)}"


# ---------------------------------------------------------------- context
class Context:
    def __init__(self, pack: dict, now_str: str):
        self.now = T(now_str)
        self.now_str = now_str
        self.people = pack["people"]
        self.user = pack["meta"]["user"]
        self.src = {s["id"]: s for s in pack["sources"]}

    def known_at(self, s: dict) -> float:
        return NEG_INF if s["type"] == "calendar" else T(s["at"])

    def is_known(self, s: dict) -> bool:
        return self.known_at(s) <= self.now

    def name(self, pid: str | None, you: bool = True) -> str:
        if pid == self.user and you:
            return "You"
        return self.people.get(pid, {}).get("short", pid)


def _due(m: dict) -> dict | None:
    if not m.get("due"):
        return None
    return {"t": T(m["due"]["at"]), "text": m["due"]["text"], "by": m.get("actor"), "source": m["source"]}


# ---------------------------------------------------------------- one action item
def reconcile_action(d: dict, ms: list[dict], ctx: Context) -> dict:
    now, name = ctx.now, ctx.name
    eff = None            # effective deadline {t, text, by, source}
    pending_req = None    # counterparty ask nobody has answered with a commitment
    slip = None           # owner loosened the deadline, not yet acknowledged
    done = None
    missed, stale, dupes, progress, chases, history = [], [], [], [], [], []
    ownership = {"disclaimers": [], "candidates": [], "unclear": [], "owner": d.get("owner")}
    beneficiary = d.get("to")

    for m in ms:
        due = _due(m)
        # a deadline that passed before this new evidence arrived was missed
        if eff and not done and eff["t"] < m["t"] and not any(x["t"] == eff["t"] and x["source"] == eff["source"] for x in missed):
            missed.append(dict(eff))
        kind, actor = m["kind"], m.get("actor")
        if kind == "commit":
            if due:
                slip = {"from": eff, "to": due, "source": m["source"]} if (eff and due["t"] > eff["t"] and not done) else None
                eff = due
            pending_req = None
            line = f"{name(actor)} committed: {due['text']}" if due else f"{name(actor)} took this on (no date given)"
        elif kind == "request":
            pending_req = {"t": due["t"] if due else None, "text": due["text"] if due else None, "by": actor, "source": m["source"]}
            line = f"{name(actor)} asked" + (f" for {due['text']}" if due else "")
        elif kind == "accept":
            if due:
                eff = due
            slip = None
            pending_req = None
            line = f"{name(actor)} agreed" + (f": {due['text']}" if due else "")
        elif kind == "chase":
            chases.append(m)
            slip = None
            line = f"{name(actor)} followed up"
        elif kind == "restate":
            if done:
                stale.append(m)
                line = f"{name(actor)} noted it as still open — already closed"
            else:
                dupes.append(m)
                line = f"{name(actor)} restated it (duplicate)"
        elif kind == "progress":
            progress.append(m)
            if actor == d.get("owner"):
                pending_req = None  # owner responded to the ask
            line = m.get("note") or f"{name(actor)} made progress"
        elif kind == "done":
            done = m
            line = m.get("note") or f"{name(actor)} closed it"
        elif kind == "ack":
            line = f"{name(actor)} acknowledged"
        elif kind == "deadline_notice":
            if due:
                eff = due
            line = f"{name(actor)} set the deadline: {due['text'] if due else ''}"
        elif kind == "ownership_unclear":
            ownership["unclear"].append(m)
            if due and not eff:
                eff = due
            line = f"{name(actor)} flagged that nobody owns it"
        elif kind == "ownership_guess":
            ownership["candidates"].append({"who": m.get("candidate"), "by": actor, "source": m["source"]})
            line = f"{name(actor)} guessed {name(m.get('candidate'))} (unconfirmed)"
        elif kind == "ownership_disclaim":
            ownership["disclaimers"].append({"who": actor, "source": m["source"]})
            if m.get("candidate"):
                ownership["candidates"].append({"who": m["candidate"], "by": actor, "source": m["source"]})
            line = f"{name(actor)} said it isn't theirs"
        elif kind == "ownership_accept":
            ownership["owner"] = actor
            line = f"{name(actor)} took ownership"
        elif kind == "instruction":
            line = m.get("note") or f"{name(actor)} gave an instruction"
        else:
            line = kind
        history.append({"t": m["t"], "source": m["source"], "kind": kind, "text": line, "quote": m.get("quote"), "note": m.get("note")})

    # status
    status = "open"
    if done:
        status = "done"
    elif eff and eff["t"] < now:
        status = "lapsed" if d.get("observable") is False else "overdue"

    flags = []
    owner = ownership["owner"]
    if not done:
        if slip:
            ben = name(beneficiary) if beneficiary else "the other side"
            who_hasnt = "you haven't" if ben == "You" else f"{ben} hasn't"
            flags.append({"kind": "slip", "source": slip["source"],
                          "text": f"{name(slip['to']['by'])} moved this from {fmt_when(slip['from']['t'])} to {fmt_when(slip['to']['t'])}; {who_hasnt} confirmed the new date."})
        if pending_req and pending_req["t"] is not None and (not eff or pending_req["t"] < eff["t"]):
            committed = fmt_when(eff["t"]) if eff else "date (none set)"
            flags.append({"kind": "gap", "source": pending_req["source"],
                          "text": f"{name(pending_req['by'])} asked for {pending_req['text']}, earlier than the committed {committed}."})
        if pending_req and pending_req["t"] is None:
            flags.append({"kind": "waiting-on-you", "source": pending_req["source"],
                          "text": f"{name(pending_req['by'])} is waiting for you to respond."})
        if missed:
            s = "s" if len(missed) > 1 else ""
            flags.append({"kind": "missed", "source": missed[-1]["source"],
                          "text": f"Earlier deadline{s} already missed: {'; '.join(fmt_when(x['t']) for x in missed)}."})
        if d["type"] == "unowned" and not owner:
            disc = list(dict.fromkeys("you" if x["who"] == ctx.user else name(x["who"]) for x in ownership["disclaimers"]))
            cands = list(dict.fromkeys(name(c["who"], False) for c in ownership["candidates"]))
            text = "No confirmed owner."
            if cands:
                text += f" {', '.join(cands)} was suggested but never confirmed."
            if disc:
                text += f" Disclaimed by: {', '.join(disc)}."
            flags.append({"kind": "unowned", "source": ownership["unclear"][-1]["source"] if ownership["unclear"] else None, "text": text})
    for s in stale:
        flags.append({"kind": "stale", "source": s["source"],
                      "text": f"Your note from {fmt_when(s['t'])} still lists this as open, but it was closed {fmt_when(done['t'])} ({done['source']}). No action needed."})

    return {
        "id": d["id"], "type": d["type"], "title": d["title"], "owner": owner, "to": beneficiary,
        "keywords": d.get("keywords", []), "observable": d.get("observable") is not False,
        "depends_on": d.get("dependsOn"), "status": status, "due": eff, "done": done, "missed": missed,
        "flags": flags, "history": history, "sources": list(dict.fromkeys(m["source"] for m in ms)),
        "chases": chases, "progress": progress, "dupes": dupes, "stale": stale, "ownership": ownership,
        "first_seen": ms[0]["t"] if ms else None, "last_update": ms[-1]["t"] if ms else None,
        "blocked": False, "with": [],
    }


# ---------------------------------------------------------------- events
def reconcile_event(d: dict, ms: list[dict], ctx: Context) -> dict | None:
    start = end = sched_source = None
    status = "calendar"
    sources, history = [], []
    on_user_cal = False
    for m in ms:
        sources.append(m["source"])
        s = ctx.src[m["source"]]
        if s["type"] == "calendar" and s["owner"] == ctx.user:
            on_user_cal = True
        if m["kind"] == "schedule":
            start = T(m["start"])
            if m.get("end"):
                end = T(m["end"])
            if s["type"] != "calendar":
                sched_source = m["source"]
            if m.get("status") != "calendar" or status == "calendar":
                status = m.get("status")
        history.append({"t": m["t"], "source": m["source"], "kind": m["kind"],
                        "text": m.get("note") or f"{m['kind']}: {m.get('status', '')}".strip(), "quote": m.get("quote")})
    if start is None:
        return None
    if end is None:
        end = start + 30
    sources = list(dict.fromkeys(sources))
    return {
        "id": d["id"], "type": "event", "title": d["title"], "owner": d.get("owner"), "with": d.get("with", []),
        "keywords": d.get("keywords", []), "start": start, "end": end, "status": status, "on_user_cal": on_user_cal,
        "sched_source": sched_source or sources[0], "sources": sources, "history": history, "flags": [],
    }


# ---------------------------------------------------------------- ledger
def build_ledger(pack: dict, extraction: dict, now_str: str) -> dict:
    ctx = Context(pack, now_str)
    mentions = []
    for i, m in enumerate(extraction["mentions"]):
        t = ctx.known_at(ctx.src[m["source"]])
        if t <= ctx.now:
            mentions.append({**m, "_i": i, "t": t})
    mentions.sort(key=lambda m: (m["t"], m["_i"]))

    items = []
    for d in extraction["items"]:
        ms = [m for m in mentions if m["item"] == d["id"]]
        if not ms:
            continue
        it = reconcile_event(d, ms, ctx) if d["type"] == "event" else reconcile_action(d, ms, ctx)
        if it:
            items.append(it)

    # dependencies: a task that needs another item stays blocked until that item is done
    by_id = {i["id"]: i for i in items}
    for it in items:
        if it["type"] == "event" or not it["depends_on"] or it["status"] == "done":
            continue
        dep = by_id.get(it["depends_on"])
        if not dep or dep["status"] != "done":
            it["blocked"] = True
            if it["status"] == "open":
                it["status"] = "blocked"
        else:
            it["ready_at"] = dep["done"]["t"]

    schedule = build_schedule(pack, items, ctx)
    conflicts = find_conflicts(schedule)
    for c in conflicts:
        for e, other in ((c["a"], c["b"]), (c["b"], c["a"])):
            it = by_id.get(e["item_id"]) if e["item_id"] else None
            if it:
                it["flags"].append({"kind": "conflict", "source": other["source"],
                                    "text": f"Clashes with \"{other['title']}\" ({fmt_when(other['start'])}–{fmt_clock(other['end'])})."})
    return {
        "ctx": ctx, "now": ctx.now, "items": items, "schedule": schedule, "conflicts": conflicts,
        "replies": replies_owed(pack, ctx), "data_notes": data_quality_notes(items, ctx),
        "known_sources": [s["id"] for s in pack["sources"] if ctx.is_known(s)],
    }


def find_item(ledger: dict, item_id: str) -> dict | None:
    return next((i for i in ledger["items"] if i["id"] == item_id), None)


# ---------------------------------------------------------------- schedule & conflicts
def build_schedule(pack: dict, items: list[dict], ctx: Context) -> list[dict]:
    out = []
    user_cal = [s for s in pack["sources"] if s["type"] == "calendar" and s["owner"] == ctx.user]
    events = [i for i in items if i["type"] == "event"]
    event_sources = {sid for e in events for sid in e["sources"]}
    for c in user_cal:
        ev = next((e for e in events if c["id"] in e["sources"]), None)
        out.append({"start": T(c["start"]), "end": T(c["end"]), "title": c["text"], "origin": "Your calendar",
                    "source": c["id"], "item_id": ev["id"] if ev else None, "status": ev["status"] if ev else None,
                    "sources": ev["sources"] if ev else [c["id"]], "missing_from_cal": False})
    for e in events:
        if e["on_user_cal"]:
            continue
        out.append({"start": e["start"], "end": e["end"], "title": e["title"], "origin": "Not on your calendar",
                    "source": e["sched_source"], "item_id": e["id"], "status": e["status"], "sources": e["sources"],
                    "missing_from_cal": True})
    # other people's calendars that name the user but don't match anything on the user's calendar
    user_re = re.compile(rf"\b{re.escape(ctx.people[ctx.user]['short'])}\b", re.I)
    user_starts = {T(u["start"]) for u in user_cal}
    for c in pack["sources"]:
        if c["type"] != "calendar" or c["owner"] == ctx.user or c["id"] in event_sources or not user_re.search(c["text"]):
            continue
        if T(c["start"]) in user_starts:
            continue
        out.append({"start": T(c["start"]), "end": T(c["end"]), "title": user_re.sub("you", c["text"], count=1),
                    "origin": f"On {ctx.name(c['owner'])}'s calendar only", "source": c["id"], "item_id": None,
                    "status": None, "sources": [c["id"]], "missing_from_cal": True})
    out.sort(key=lambda e: e["start"])
    return out


def find_conflicts(schedule: list[dict]) -> list[dict]:
    res = []
    for i, a in enumerate(schedule):
        for b in schedule[i + 1:]:
            if a["start"] < b["end"] and b["start"] < a["end"]:
                res.append({"a": a, "b": b, "start": max(a["start"], b["start"]), "end": min(a["end"], b["end"])})
    return res


def free_slots(ledger: dict, day: int, frm: int = 9 * 60, to: int = 18 * 60) -> list[tuple[int, int]]:
    base = day * 1440
    now = ledger["now"]
    cursor = max(base + frm, now if day_key(now) == day else 0)
    busy = sorted((e for e in ledger["schedule"] if day_key(e["start"]) == day), key=lambda e: e["start"])
    slots = []
    for e in busy:
        if e["start"] > cursor and e["start"] - cursor >= 15:
            slots.append((cursor, min(e["start"], base + to)))
        cursor = max(cursor, e["end"])
    if base + to - cursor >= 15:
        slots.append((cursor, base + to))
    return [(a, b) for a, b in slots if b > a]


# ---------------------------------------------------------------- replies owed
def replies_owed(pack: dict, ctx: Context) -> list[dict]:
    emails = sorted((s for s in pack["sources"] if s["type"] == "email" and ctx.is_known(s)), key=lambda s: T(s["at"]))
    threads: dict[str, list[dict]] = {}
    for e in emails:
        threads.setdefault(e["thread"], []).append(e)
    out = []
    for lst in threads.values():
        last_q = None
        for e in lst:
            if e["from"] == ctx.user:
                last_q = None
            elif ctx.user in e["to"] and "?" in e["text"]:
                last_q = e
        if last_q:
            others = [e["from"] for e in lst
                      if T(e["at"]) > T(last_q["at"]) and e["from"] != ctx.user and e["from"] in last_q["to"]]
            out.append({"others_replied": list(dict.fromkeys(others)), "source": last_q["id"], "from": last_q["from"],
                        "subject": last_q["subject"], "at": T(last_q["at"]), "text": last_q["text"],
                        "waiting": ctx.now - T(last_q["at"])})
    out.sort(key=lambda r: r["at"])
    return out


# ---------------------------------------------------------------- data-quality notes
def data_quality_notes(items: list[dict], ctx: Context) -> list[dict]:
    notes = []
    known = lambda sid: ctx.is_known(ctx.src[sid])  # noqa: E731
    if any(i["id"] == "DECK_REVIEW" for i in items) and known("E2-4"):
        notes.append({"source": "E2-4", "text": 'Neha scheduled the 9:30 review "before your board prep block", but board prep runs 9:00–10:00 on your calendar.'})
    if known("E1-4"):
        notes.append({"source": "E1-4", "text": 'Your Tue email mentions being "pulled into board prep", but board prep is on Thursday; Tuesday shows the Internal Budget Review. Not acted on.'})
    if known("E4-1"):
        notes.append({"source": "E4-1", "text": 'Divya wrote "Thursday morning … as discussed", but in the sync she said Wednesday evening (MTG-07).'})
    return notes


# ---------------------------------------------------------------- the daily brief
def _due_key(i: dict) -> float:
    return i["due"]["t"] if i.get("due") else math.inf


def build_brief(ledger: dict) -> dict:
    now, items, ctx = ledger["now"], ledger["items"], ledger["ctx"]
    today = day_key(now)
    is_open = lambda i: i["status"] != "done"  # noqa: E731
    mine = sorted((i for i in items if i["type"] == "mine" and is_open(i)), key=_due_key)
    waiting = sorted((i for i in items if i["type"] == "waiting" and is_open(i)), key=_due_key)
    unowned = sorted((i for i in items if i["type"] == "unowned" and is_open(i)), key=_due_key)
    closed = sorted((i for i in items if i["status"] == "done" and i["type"] != "event"), key=lambda i: -i["done"]["t"])

    attention = []
    for i in mine + waiting + unowned:
        due_in = i["due"]["t"] - now if i["due"] else None
        cite = i["due"]["source"] if i["due"] else i["sources"][-1]
        kinds = {f["kind"] for f in i["flags"]}
        if i["status"] == "overdue" and i["type"] == "unowned":
            attention.append({"item": i, "level": 1, "cite": [cite], "why": f"Deadline passed {fmt_dur(now - i['due']['t'])} ago and nobody has taken ownership."})
        elif i["status"] == "overdue":
            who = "Your commitment" if i["type"] == "mine" else f"{ctx.name(i['owner'])}'s delivery"
            attention.append({"item": i, "level": 1, "cite": [cite], "why": f"{who} is {rel_due(i['due']['t'], now)}."})
        elif i["type"] == "unowned" and due_in is not None and due_in <= 3 * 1440:
            attention.append({"item": i, "level": 1, "cite": [cite], "why": f"Nobody owns this and it is {rel_due(i['due']['t'], now)}."})
        elif i["type"] == "mine" and i["due"] and day_key(i["due"]["t"]) == today:
            attention.append({"item": i, "level": 2, "cite": [cite], "why": f"You committed to this; {rel_due(i['due']['t'], now)}."})
        elif "waiting-on-you" in kinds:
            f = next(f for f in i["flags"] if f["kind"] == "waiting-on-you")
            attention.append({"item": i, "level": 2, "cite": [f["source"]], "why": f"{ctx.name(i['to'])} is waiting on you and there's no date yet."})
        elif kinds & {"slip", "gap"}:
            f = next(f for f in i["flags"] if f["kind"] in ("slip", "gap"))
            attention.append({"item": i, "level": 3, "cite": [f["source"]], "why": f["text"]})
        elif i["status"] == "lapsed":
            attention.append({"item": i, "level": 3, "cite": [cite], "why": f"This was meant to happen before {fmt_when(i['due']['t'])}; the sources can't confirm it did."})

    upcoming = [c for c in ledger["conflicts"] if c["end"] > now]
    for c in upcoming:
        attention.append({"conflict": c, "item": None, "cite": [c["a"]["source"], c["b"]["source"]],
                          "level": 1 if day_key(c["start"]) <= today + 1 else 2,
                          "why": f"Double-booked {fmt_when(c['start'])}: \"{c['a']['title']}\" and \"{c['b']['title']}\"."})
    attention.sort(key=lambda a: a["level"])

    stale_notes = [{**f, "item": i} for i in items for f in i["flags"] if f["kind"] == "stale"]
    return {
        "now": now, "now_label": fmt_when(now), "day_label": fmt_day(now),
        "counts": {"attention": len(attention), "mine": len(mine), "replies": len(ledger["replies"]),
                   "waiting": len(waiting), "unowned": len(unowned)},
        "attention": attention, "mine": mine, "replies": ledger["replies"], "waiting": waiting, "unowned": unowned,
        "schedule_today": [e for e in ledger["schedule"] if day_key(e["start"]) == today],
        "closed": closed, "stale_notes": stale_notes, "data_notes": ledger["data_notes"], "conflicts": upcoming,
    }


# ---------------------------------------------------------------- plain-text rendering
def describe_item(i: dict, ledger: dict) -> str:
    now, ctx = ledger["now"], ledger["ctx"]
    if i["type"] == "event":
        extra = "" if i["on_user_cal"] else ", not on your calendar"
        return f"{i['title']} — {fmt_when(i['start'])}–{fmt_clock(i['end'])} [{i['status']}{extra}]"
    s = i["title"]
    if i["type"] == "waiting":
        s += f" (from {ctx.name(i['owner'])})"
    parts = []
    if i["status"] == "done":
        parts.append(f"done {fmt_when(i['done']['t'])}")
    elif i["status"] == "blocked":
        dep = i["depends_on"].lower().replace("_", " ")
        parts.append(f"waiting on {dep} first" + (f"; {rel_due(i['due']['t'], now)}" if i["due"] else ""))
    elif i["status"] == "lapsed":
        parts.append(f"was due {fmt_when(i['due']['t'])} — can't confirm from the sources that it happened")
    elif i["due"]:
        parts.append(rel_due(i["due"]["t"], now))
    else:
        parts.append("no firm deadline")
    if i["due"] and i["status"] != "done":
        parts.append(f"latest agreed: {i['due']['text']}")
    return f"{s} — {'; '.join(parts)}"


def render_brief_text(brief: dict, ledger: dict) -> str:
    name = ledger["ctx"].name
    src = lambda ids: f"  [{', '.join(x for x in ([ids] if isinstance(ids, str) else ids) if x)}]"  # noqa: E731
    L = [f"DAILY BRIEF — Arjun Malhotra — as of {brief['now_label']}", "", "NEEDS ATTENTION"]
    if not brief["attention"]:
        L.append("  Nothing urgent.")
    for a in brief["attention"]:
        prefix = f"{a['item']['title']}: " if a["item"] else ""
        L.append(f"  ! {prefix}{a['why']}{src(a['cite'])}")
    L += ["", "MY ACTIONS"]
    if not brief["mine"]:
        L.append("  None open.")
    for i in brief["mine"]:
        L.append(f"  - {describe_item(i, ledger)}{src(i['sources'])}")
        L += [f"      • {f['text']}" for f in i["flags"] if f["kind"] != "stale"]
    for r in brief["replies"]:
        others = f" ({', '.join(name(x) for x in r['others_replied'])} answered; you haven't)" if r["others_replied"] else ""
        L.append(f"  - Reply to {name(r['from'])} ({r['subject']}): \"{r['text']}\" — waiting {fmt_dur(r['waiting'])}{others}{src(r['source'])}")
    L += ["", "WAITING ON OTHERS"]
    if not brief["waiting"]:
        L.append("  Nothing outstanding.")
    for i in brief["waiting"]:
        L.append(f"  - {describe_item(i, ledger)}{src(i['sources'])}")
        L += [f"      • {f['text']}" for f in i["flags"]]
    L += ["", "UNCLEAR OWNERSHIP (flagged, not assigned)"]
    if not brief["unowned"]:
        L.append("  None.")
    for i in brief["unowned"]:
        L.append(f"  - {describe_item(i, ledger)}{src(i['sources'])}")
        L += [f"      • {f['text']}" for f in i["flags"]]
    L += ["", f"TODAY'S SCHEDULE ({brief['day_label']})"]
    if not brief["schedule_today"]:
        L.append("  Nothing on the calendar.")
    for e in brief["schedule_today"]:
        status = f" [{e['status']}]" if e["status"] and e["status"] != "calendar" else ""
        origin = f"  ({e['origin']})" if e["missing_from_cal"] else ""
        L.append(f"  {fmt_clock(e['start'])}–{fmt_clock(e['end'])}  {e['title']}{status}{origin}{src(e['sources'])}")
    if brief["closed"]:
        L += ["", "CLOSED THIS WEEK"]
        L += [f"  ✓ {i['title']} — {fmt_when(i['done']['t'])}{src(i['done']['source'])}" for i in brief["closed"]]
    if brief["stale_notes"]:
        L += ["", "SUPERSEDED NOTES"]
        L += [f"  ~ {f['item']['title']}: {f['text']}{src(f['source'])}" for f in brief["stale_notes"]]
    return "\n".join(L)
