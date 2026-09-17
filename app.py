"""Streamlit web app for the Executive Productivity Agent.

Run:  streamlit run app.py
"""
from __future__ import annotations

import html

import altair as alt
import pandas as pd
import streamlit as st

from agent import SUGGESTED, answer, build_brief, build_ledger, describe_item, load_extraction, load_pack, render_brief_text
from agent.engine import T, day_key, fmt_clock, fmt_day, fmt_dur, fmt_when, to_iso

st.set_page_config(page_title="Arjun's daily brief — Executive Productivity Agent", page_icon="🗂️", layout="wide")


# ---------------------------------------------------------------- data
@st.cache_data
def data():
    return load_pack(), load_extraction()


PACK, EX = data()
PEOPLE = PACK["people"]
SRC = {s["id"]: s for s in PACK["sources"]}
DAY0 = T("2026-09-21T00:00")
WIN_START, WIN_LEN = 8 * 60, 12 * 60  # the scrubber shows 8 AM–8 PM each day
PRESETS = [
    ("2026-09-21T09:40", "Mon after sync"),
    ("2026-09-21T15:00", "Mon afternoon"),
    ("2026-09-22T18:15", "Tue evening"),
    ("2026-09-23T12:30", "Wed lunch"),
    ("2026-09-24T08:30", "Thu morning"),
    ("2026-09-25T18:30", "Fri after close"),
]
MESSAGES = [s for s in PACK["sources"] if s["type"] != "calendar"]

# every 15 minutes in the 8 AM–8 PM window, plus the exact arrival time of every message and preset
OPTIONS = sorted({DAY0 + d * 1440 + m for d in range(5) for m in range(WIN_START, WIN_START + WIN_LEN + 1, 15)}
                 | {T(s["at"]) for s in MESSAGES} | {T(p) for p, _ in PRESETS})


def pos(t: int) -> int:
    """Real time -> position on the compressed 8 AM–8 PM week axis."""
    d = min(4, max(0, (t - DAY0) // 1440))
    return d * WIN_LEN + min(WIN_LEN, max(0, t - DAY0 - d * 1440 - WIN_START))


if "now" not in st.session_state:
    st.session_state.now = T("2026-09-24T08:30")
if "chat" not in st.session_state:
    st.session_state.chat = []
if "slider" not in st.session_state:
    st.session_state.slider = st.session_state.now
PRESET_T = {label: T(iso) for iso, label in PRESETS}
if "preset" not in st.session_state:
    st.session_state.preset = "Thu morning"


def set_now(t: int):
    st.session_state.now = t
    st.session_state.slider = t
    st.session_state.preset = next((lab for lab, pt in PRESET_T.items() if pt == t), None)


def on_preset():
    if st.session_state.preset:
        set_now(PRESET_T[st.session_state.preset])


def on_slider():
    set_now(st.session_state.slider)


# ---------------------------------------------------------------- styles
st.markdown("""
<style>
.block-container { padding-top: 3.2rem; max-width: 1280px; }
.who { color: rgba(128,128,128,1); font-size: .9rem; margin-bottom: -.4rem; }
.who b { color: inherit; }
.clock { font-size: clamp(2.6rem, 6vw, 4.6rem); font-weight: 800; letter-spacing: -.03em; line-height: 1; margin: .3rem 0 .1rem; }
.clock small { font-size: .38em; font-weight: 500; letter-spacing: 0; opacity: .65; margin-left: .4rem; }
.read { font-size: .85rem; opacity: .7; }
.summary { font-size: 1.1rem; margin: .2rem 0 .8rem; }
.chip { display: inline-block; border: 1px solid rgba(128,128,128,.45); border-radius: 4px; padding: 0 6px; margin: 2px 3px 2px 0;
        font-size: .72rem; font-weight: 600; line-height: 1.5; opacity: .85; cursor: help; white-space: nowrap; }
.att { border-radius: 8px; padding: .55rem .8rem; margin-bottom: .35rem; }
.att b { display: block; }
.lvl1 { background: rgba(179,38,30,.13); } .lvl1 b { color: #c0392b; }
.lvl2 { background: rgba(214,140,0,.16); }
.lvl3 { background: rgba(128,128,128,.12); }
.pill { font-size: .72rem; font-weight: 700; padding: 1px 8px; border-radius: 999px; margin-right: 6px; vertical-align: 2px; }
.p-overdue { background: rgba(179,38,30,.15); color: #c0392b; }
.p-done { background: rgba(44,106,56,.16); color: #2e8540; }
.p-open { background: rgba(29,90,72,.14); color: #2a8a6c; }
.p-blocked, .p-lapsed { background: rgba(214,140,0,.18); color: #a86b00; }
.ititle { font-weight: 650; font-size: 1.02rem; }
.when { opacity: .72; font-size: .9rem; margin: .15rem 0 .35rem; }
.flag { border-radius: 6px; padding: .3rem .6rem; margin: .25rem 0; font-size: .88rem; }
.f-warn { background: rgba(214,140,0,.15); } .f-bad { background: rgba(179,38,30,.12); } .f-muted { background: rgba(128,128,128,.12); }
.trail { border-left: 2px solid rgba(128,128,128,.35); padding-left: .8rem; margin: .4rem 0; }
.trail div { margin-bottom: .55rem; font-size: .88rem; }
.trail time { display: block; font-size: .75rem; opacity: .65; }
.trail q { display: block; font-style: italic; opacity: .75; }
.sched div { padding: .3rem 0; border-bottom: 1px solid rgba(128,128,128,.18); font-size: .92rem; }
.sched .t { display: inline-block; min-width: 125px; opacity: .7; }
.sched .past { opacity: .45; }
.tag { font-size: .72rem; font-weight: 600; padding: 1px 6px; border-radius: 4px; margin-left: 4px; background: rgba(128,128,128,.15); }
.tag.bad { background: rgba(179,38,30,.15); color: #c0392b; } .tag.warn { background: rgba(214,140,0,.18); color: #a86b00; }
.ans li { margin-bottom: .2rem; } .ans li.muted { opacity: .65; } .ans li.bad::marker { color: #c0392b; } .ans li.warn::marker { color: #d68c00; } .ans li.good::marker { color: #2e8540; }
.src-text { font-size: 1.05rem; padding: .7rem .9rem; border-radius: 8px; background: rgba(128,128,128,.1); }
mark { background: rgba(214,140,0,.3); color: inherit; padding: 0 2px; }
.future { opacity: .45; }
</style>
""", unsafe_allow_html=True)

esc = html.escape


def src_label(sid: str) -> str:
    s = SRC.get(sid)
    if not s:
        return sid
    if s["type"] == "email":
        return f"Email from {PEOPLE[s['from']]['short']}: {s['subject']}"
    if s["type"] == "calendar":
        return f"{PEOPLE[s['owner']]['short']}'s calendar"
    return "Your voice note" if s["type"] == "voice" else "Leadership Sync transcript"


def chips(ids) -> str:
    ids = [ids] if isinstance(ids, str) else (ids or [])
    out = []
    for sid in dict.fromkeys(i for i in ids if i):
        s = SRC.get(sid, {})
        tip = f"{src_label(sid)} — {s.get('text', '')}"
        out.append(f'<span class="chip" title="{esc(tip, quote=True)}">{esc(sid)}</span>')
    return "".join(out)


def highlighted(sid: str) -> str:
    text = esc(SRC[sid]["text"])
    for q in sorted({m["quote"] for m in EX["mentions"] if m["source"] == sid}, key=len, reverse=True):
        e = esc(q)
        if e in text and f"<mark>{e}" not in text:
            text = text.replace(e, f"<mark>{e}</mark>", 1)
    return text


# ---------------------------------------------------------------- compute
now = st.session_state.now
ledger = build_ledger(PACK, EX, to_iso(now))
brief = build_brief(ledger)
name = ledger["ctx"].name

# ---------------------------------------------------------------- sidebar: evidence lookup
with st.sidebar:
    st.subheader("Look up a source")
    st.caption("Every ID in the brief (MTG, E, VN, CAL) is a line of the original data. Hover a chip to preview it.")
    sid = st.selectbox("Source ID", [s["id"] for s in PACK["sources"]], index=[s["id"] for s in PACK["sources"]].index("E2-4"),
                       format_func=lambda x: f"{x} — {src_label(x)}")
    s = SRC[sid]
    if s["type"] == "email":
        st.markdown(f"**From** {PEOPLE[s['from']]['name']}  \n**To** {', '.join(PEOPLE[x]['name'] for x in s['to'])}  \n"
                    f"**Subject** {s['subject']}  \n**Sent** {fmt_when(T(s['at']))}")
    elif s["type"] == "calendar":
        st.markdown(f"**Calendar** {PEOPLE[s['owner']]['name']}  \n**When** {fmt_when(T(s['start']))}–{fmt_clock(T(s['end']))}")
    else:
        when = "Mon 21 Sep, 9:00–9:35 AM" if s["type"] == "meeting" else fmt_when(T(s["at"]))
        st.markdown(f"**{'Voice note' if s['type'] == 'voice' else 'Speaker'}** {PEOPLE[s['speaker']]['name']}  \n**Recorded** {when}")
    st.markdown(f'<div class="src-text">{highlighted(sid)}</div>', unsafe_allow_html=True)
    if s["type"] != "calendar" and T(s["at"]) > now:
        st.warning("Not received yet at the selected time, so the brief ignores it.")
    used = list(dict.fromkeys(next(i["title"] for i in EX["items"] if i["id"] == m["item"]) for m in EX["mentions"] if m["source"] == sid))
    st.caption("Used for: " + "; ".join(used) if used else "Not linked to any tracked item.")
    st.divider()
    st.download_button("Download brief as text", render_brief_text(brief, ledger), file_name=f"brief-{to_iso(now)}.txt")

# ---------------------------------------------------------------- header + time control
dt_day = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][(day_key(now) - day_key(DAY0)) % 7]
known = len([x for x in ledger["known_sources"] if SRC[x]["type"] != "calendar"])
st.markdown(f'<div class="who"><b>Arjun Malhotra</b>, VP Sales, Veridian Corp — Executive Productivity Agent</div>'
            f'<div class="clock">{fmt_clock(now)}<small>{dt_day} {fmt_day(now).split(" ", 1)[1]}</small></div>'
            f'<div class="read">Read {known} of {len(MESSAGES)} messages, notes and transcript lines received so far, plus 4 calendars.</div>',
            unsafe_allow_html=True)

st.write("")
st.caption("Pick a moment in the week. The brief only uses what had arrived by then.")
st.pills("Jump to", list(PRESET_T), key="preset", on_change=on_preset, label_visibility="collapsed")

# evidence timeline
rows = [{"pos": pos(T(s["at"])), "id": s["id"], "kind": {"email": "Email", "meeting": "Leadership Sync", "voice": "Your voice note"}[s["type"]],
         "when": fmt_when(T(s["at"])), "who": PEOPLE[s.get("from") or s.get("speaker")]["short"],
         "text": s["text"], "arrived": "yes" if T(s["at"]) <= now else "not yet"} for s in MESSAGES]
df = pd.DataFrame(rows)
axis = alt.Axis(values=[0, 720, 1440, 2160, 2880], labelExpr="['Mon 21','Tue 22','Wed 23','Thu 24','Fri 25'][datum.value/720]",
                title=None, grid=True, tickSize=0, labelAlign="left", labelPadding=4)
scale = alt.Scale(domain=[0, 5 * WIN_LEN])
points = alt.Chart(df).mark_point(filled=True, size=110).encode(
    x=alt.X("pos:Q", scale=scale, axis=axis),
    y=alt.Y("kind:N", title=None, sort=["Leadership Sync", "Email", "Your voice note"]),
    color=alt.Color("kind:N", legend=None, scale=alt.Scale(domain=["Email", "Leadership Sync", "Your voice note"], range=["#2a8a6c", "#7b4fb3", "#c8642a"])),
    shape=alt.Shape("kind:N", legend=None, scale=alt.Scale(domain=["Email", "Leadership Sync", "Your voice note"], range=["circle", "square", "diamond"])),
    opacity=alt.condition(alt.datum.arrived == "yes", alt.value(1), alt.value(0.25)),
    tooltip=["id", "who", "when", "text"],
)
rule = alt.Chart(pd.DataFrame({"pos": [pos(now)]})).mark_rule(color="#2a8a6c", size=3).encode(x=alt.X("pos:Q", scale=scale))
past = alt.Chart(pd.DataFrame({"a": [0], "b": [pos(now)]})).mark_rect(color="#2a8a6c", opacity=0.08).encode(x="a:Q", x2="b:Q")
st.altair_chart((past + points + rule).properties(height=130), width="stretch")

st.select_slider("Moment in the week", options=OPTIONS, format_func=fmt_when, key="slider",
                 on_change=on_slider, label_visibility="collapsed")

# ---------------------------------------------------------------- views
view = st.radio("View", ["📋 Brief", "💬 Ask", "📚 Sources"], horizontal=True, key="view", label_visibility="collapsed")

STATUS = {"overdue": "Overdue", "done": "Done", "blocked": "Blocked", "lapsed": "Can't verify", "open": "Open"}
FLAG_CLASS = {"stale": "muted", "missed": "bad", "unowned": "bad", "conflict": "bad"}


def item_card(i: dict):
    with st.container(border=True):
        when = describe_item(i, ledger).split(" — ", 1)[1]
        flags = "".join(f'<div class="flag f-{FLAG_CLASS.get(f["kind"], "warn")}">{esc(f["text"])} {chips(f["source"])}</div>'
                        for f in i["flags"] if f["kind"] != "stale")
        st.markdown(f'<span class="pill p-{i["status"]}">{STATUS.get(i["status"], i["status"])}</span>'
                    f'<span class="ititle">{esc(i["title"])}</span><div class="when">{esc(when)}</div>{flags}'
                    f'<div>{chips(i["sources"])}</div>', unsafe_allow_html=True)
        with st.expander(f"How I know ({len(i['history'])} updates)"):
            trail = "".join(
                f'<div><time>{"Calendar" if h["t"] == float("-inf") else fmt_when(h["t"])}</time>{esc(h["text"])}'
                f'<q>{esc(h["quote"] or "")}</q>{chips(h["source"])}</div>' for h in i["history"])
            st.markdown(f'<div class="trail">{trail}</div>', unsafe_allow_html=True)


if view == "📋 Brief":
    c = brief["counts"]
    parts = [f"**{c['attention']}** need attention"] if c["attention"] else []
    parts.append(f"**{c['mine']}** open action{'s' if c['mine'] != 1 else ''} of yours")
    if c["replies"]:
        parts.append(f"**{c['replies']}** repl{'ies' if c['replies'] != 1 else 'y'} owed")
    parts.append(f"**{c['waiting']}** waiting on others")
    if c["unowned"]:
        parts.append(f"**{c['unowned']}** with no owner")
    st.markdown(", ".join(parts) + ".")

    with st.container(border=True):
        st.markdown(f"#### Needs your attention ({len(brief['attention'])})")
        if not brief["attention"]:
            st.caption("Nothing urgent right now.")
        for a in brief["attention"]:
            title = a["item"]["title"] if a["item"] else "Calendar clash"
            st.markdown(f'<div class="att lvl{a["level"]}"><b>{esc(title)}</b>{esc(a["why"])} {chips(a["cite"])}</div>',
                        unsafe_allow_html=True)

    left, right = st.columns(2, gap="large")
    with left:
        st.markdown(f"#### My actions ({len(brief['mine'])})")
        if not brief["mine"]:
            st.caption("No open commitments.")
        for i in brief["mine"]:
            item_card(i)
        st.markdown(f"#### Replies owed ({len(brief['replies'])})")
        if not brief["replies"]:
            st.caption("No unanswered questions.")
        for r in brief["replies"]:
            others = f" — {', '.join(name(x) for x in r['others_replied'])} answered, you haven't" if r["others_replied"] else ""
            with st.container(border=True):
                st.markdown(f'<b>{esc(name(r["from"]))}: {esc(r["subject"])}</b><br>“{esc(r["text"])}”'
                            f'<div class="when">Waiting {fmt_dur(r["waiting"])}{esc(others)} {chips(r["source"])}</div>',
                            unsafe_allow_html=True)
    with right:
        st.markdown(f"#### Waiting on others ({len(brief['waiting'])})")
        if not brief["waiting"]:
            st.caption("Nobody owes you anything right now.")
        for i in brief["waiting"]:
            item_card(i)
        st.markdown(f"#### No clear owner ({len(brief['unowned'])})")
        if not brief["unowned"]:
            st.caption("Everything has an owner.")
        for i in brief["unowned"]:
            item_card(i)
        if brief["unowned"]:
            st.caption("Flagged, not assigned. The agent will not pick an owner for you.")

    left, right = st.columns(2, gap="large")
    with left:
        st.markdown(f"#### Today, {brief['day_label']}")
        rows_html = []
        for e in brief["schedule_today"]:
            clash = any(e is cf["a"] or e is cf["b"] for cf in brief["conflicts"])
            tags = ""
            if e["status"] and e["status"] != "calendar":
                tags += f'<span class="tag">{esc(e["status"])}</span>'
            if e["missing_from_cal"]:
                tags += f'<span class="tag warn">{esc(e["origin"])}</span>'
            if clash:
                tags += '<span class="tag bad">Overlaps</span>'
            cls = "past" if e["end"] <= now else ""
            rows_html.append(f'<div class="{cls}"><span class="t">{fmt_clock(e["start"])}–{fmt_clock(e["end"])}</span>'
                             f'<b>{esc(e["title"])}</b>{tags} {chips(e["sources"])}</div>')
        st.markdown(f'<div class="sched">{"".join(rows_html)}</div>' if rows_html else "Nothing on the calendar today.",
                    unsafe_allow_html=True)
    with right:
        st.markdown(f"#### Closed this week ({len(brief['closed'])})")
        if not brief["closed"]:
            st.caption("Nothing closed yet.")
        for i in brief["closed"]:
            st.markdown(f'✅ **{esc(i["title"])}** <span class="when">— {fmt_when(i["done"]["t"])}</span> {chips(i["done"]["source"])}',
                        unsafe_allow_html=True)

    noticed = [(f"{f['item']['title']}: {f['text']}", f["source"]) for f in brief["stale_notes"]] + \
              [(n["text"], n["source"]) for n in brief["data_notes"]]
    if noticed:
        with st.expander("Things I noticed but didn't act on"):
            for text, sid in noticed:
                st.markdown(f"- {esc(text)} {chips(sid)}", unsafe_allow_html=True)


# ---------------------------------------------------------------- ask
def ask(q: str):
    q = (q or "").strip()
    if q:
        st.session_state.chat.append({"q": q, "as_of": fmt_when(st.session_state.now),
                                      "a": answer(q, build_ledger(PACK, EX, to_iso(st.session_state.now)))})


if view == "💬 Ask":
    st.caption(f"Answers use only the sources, as of {fmt_when(now)}. Each line shows the evidence it came from.")
    sc = st.columns(2)
    for n, s in enumerate(SUGGESTED):
        sc[n % 2].button(s, on_click=ask, args=(s,), key=f"s{n}", width="stretch")
    for turn in st.session_state.chat:
        with st.chat_message("user"):
            st.markdown(f"{esc(turn['q'])}  \n<small style='opacity:.6'>as of {turn['as_of']}</small>", unsafe_allow_html=True)
        with st.chat_message("assistant", avatar="🗂️"):
            a = turn["a"]
            lis = "".join(f'<li class="{ln["tone"] or ""}">{esc(ln["text"])} {chips(ln["sources"])}</li>' for ln in a["lines"])
            st.markdown(f"**{esc(a['title'])}**<ul class='ans'>{lis}</ul>", unsafe_allow_html=True)
    if st.session_state.chat and st.button("Clear conversation"):
        st.session_state.chat = []
        st.rerun()
    q = st.chat_input("Ask about your week, e.g. What did I promise Raghav?")
    if q:
        ask(q)
        st.rerun()

# ---------------------------------------------------------------- sources
if view == "📚 Sources":
    st.caption("Faded rows had not arrived yet at the selected time. Calendars are a snapshot of the week, so they count as visible from Monday.")

    def src_row(s):
        t = T(s["at"])
        who = (f"{PEOPLE[s['from']]['short']} → {', '.join(PEOPLE[x]['short'] for x in s['to'])}"
               if s["type"] == "email" else PEOPLE[s["speaker"]]["short"])
        late = " (not received yet)" if t > now else ""
        return (f'<div class="{"future" if t > now else ""}" style="margin-bottom:.5rem">{chips(s["id"])} '
                f'<small style="opacity:.7">{esc(who)}, {fmt_when(t)}{late}</small><br>{esc(s["text"])}</div>')

    st.markdown("#### Leadership Sync, Mon 21 Sep 9:00–9:35")
    st.markdown("".join(src_row(s) for s in PACK["sources"] if s["type"] == "meeting"), unsafe_allow_html=True)
    st.markdown("#### Email threads")
    for subject in dict.fromkeys(s["subject"] for s in PACK["sources"] if s["type"] == "email"):
        with st.expander(subject):
            st.markdown("".join(src_row(s) for s in PACK["sources"] if s.get("subject") == subject), unsafe_allow_html=True)
    st.markdown("#### Your voice notes")
    st.markdown("".join(src_row(s) for s in PACK["sources"] if s["type"] == "voice"), unsafe_allow_html=True)
    st.markdown("#### Calendars")
    for pid in ("arjun", "neha", "raghav", "divya"):
        with st.expander(f"{PEOPLE[pid]['name']}'s calendar"):
            st.dataframe(pd.DataFrame([{"ID": s["id"], "Day": fmt_day(T(s["start"])),
                                        "Time": f"{fmt_clock(T(s['start']))}–{fmt_clock(T(s['end']))}", "Event": s["text"]}
                                       for s in PACK["sources"] if s["type"] == "calendar" and s["owner"] == pid]),
                         hide_index=True, width="stretch")
