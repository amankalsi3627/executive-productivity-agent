# Architecture and process flow

## Design principle

**The LLM reads; code decides.**

Language understanding (who committed to what, and which words are a deadline) is the LLM's job. Everything that must be *correct and explainable* is deterministic code that can be tested:

- the latest agreed date
- whether something is overdue
- whether two meetings overlap
- whether an item has an owner

The two halves meet at a strict, validated contract: **mentions with verbatim quotes**.

```mermaid
flowchart LR
  subgraph Inputs
    A[Leadership Sync transcript]
    B[25 emails, 5 threads]
    C[4 calendars]
    D[2 voice memos]
  end
  Inputs --> N[1. Normalise<br/>one evidence record per line<br/>id, timestamp, author, verbatim text]
  N --> X[2. Extract - LLM<br/>items + mentions<br/>kind, actor, due, quote]
  X --> V{3. Validate<br/>source exists?<br/>quote verbatim?<br/>actor wrote it?}
  V -- errors --> X
  V -- ok --> S[(mentions.json<br/>reviewed snapshot)]
  S --> R[4. Reconcile - code<br/>as of chosen NOW]
  N --> R
  R --> L[(Ledger<br/>items, status, flags,<br/>history, schedule,<br/>conflicts, replies owed)]
  L --> BR[5a. Daily brief]
  L --> QA[5b. Q&A router]
  QA -. optional .-> LLM2[LLM phrasing<br/>ledger only, cite IDs]
  BR --> UI[Streamlit app / CLI]
  QA --> UI
```

![Architecture](presentation/architecture.png)

## Stages

**1. Normalise** (`data/sources.json`)
Each meeting line, email, voice memo and calendar entry becomes one record with a stable ID (`MTG-03`, `E1-4`, `VN-2`, `CAL-A08`), a timestamp, an author and the verbatim text. Meeting lines are timestamped at the end of the meeting (9:35). Calendars are a week snapshot, so they are visible at all times.

**2. Extract** (`scripts/extract.py`, snapshot in `data/mentions.json`)
The LLM produces two things:
- **items**: deduplicated real-world actions, typed `mine`, `waiting`, `unowned` or `event`.
- **mentions**: one per source that says something about an item, with a `kind` (commit, request, accept, chase, restate, progress, done, deadline_notice, ownership_*, schedule), the actor, a resolved `due` and a **verbatim quote**.

Relative dates ("end of day tomorrow") are resolved against the source's own timestamp using a fixed interpretation table (see ASSUMPTIONS.md).

**3. Validate** (`agent/validate.py`)
The validator rejects a mention if any of these fail:
- the cited source exists
- the quote appears verbatim in that source
- the actor is the email's sender or the line's speaker
- the item exists
- the dates fall inside the exercise week

On failure, the extractor sends the errors back to the model once. Anything still ungrounded is dropped, never kept. The committed snapshot passes all checks (`pytest`).

**4. Reconcile** (`agent/engine.py`) — pure functions of `(sources, mentions, now)`
- **Time travel:** mentions whose source arrived after `now` are ignored, so the brief for Monday morning cannot "know" Wednesday's emails.
- **Deadline state machine** per item, applied in time order:

| Mention | Effect |
|---|---|
| `commit` by the owner | Sets the deadline. A later date than before is a **slip**, flagged until the other side responds. |
| `request` by the counterparty | Not binding. If it asks for an earlier date than the commitment, it is flagged as a **gap**. |
| `accept` / `chase` by the counterparty | Clears the slip flag. |
| New evidence arrives after the current deadline has passed | That deadline is recorded as **missed**. |
| `done` | Closes the item. A later `restate` (e.g. a voice note) is flagged **stale**. |

- **Status:** `done`, `overdue`, `open`, `blocked` (depends on another item) or `lapsed`. `lapsed` is used when completion can't be seen in these sources, such as Arjun reading a report.
- **Ownership:** only an explicit `ownership_accept` sets an owner. Guesses and disclaimers are shown as evidence.
- **Schedule:** the schedule merges three things: Arjun's calendar, events agreed by email, and other people's calendar entries that name Arjun. The engine then detects overlaps and entries missing from Arjun's calendar.
- **Replies owed:** the latest inbound question in a thread with no later email from Arjun. If another recipient answered, the agent notes that.

**5. Present** (`agent/qa.py`, `app.py`, `cli.py`)
- **The brief** ranks attention in three levels: (1) overdue, unowned-and-close, or a clash today or tomorrow; (2) due today, or someone waiting on Arjun; (3) date mismatches and unverifiable tasks.
- **Q&A** is an intent router (promises, today, waiting, ownership, overdue, conflicts, replies, free time, schedule, deadlines, topic history). Every answer line carries its source IDs. Unknown questions are refused, with suggestions.
- **Optional:** `--llm` sends the *ledger*, never the raw inbox, to Claude for phrasing, with instructions to cite IDs and never assign owners.

## Why this shape

| Risk | Mitigation |
|---|---|
| Hallucinated tasks or owners | Verbatim-quote validation, `owner: null` preserved, tests |
| Stale or contradictory sources | Time-ordered state machine, stale and slip flags, full history trail |
| "Friday" means nothing without a clock | Every computation takes `now`, and the UI lets the reviewer move it |
| Reviewer can't run it | Hosted Streamlit app, `pip install -r requirements.txt`, plus a CLI |
| LLM cost and nondeterminism | Extraction runs once and is snapshotted. Brief and Q&A are instant and repeatable. |

## Scaling beyond the exercise

Swap `data/sources.json` for connectors (Gmail, Outlook, Calendar, a meeting-transcript tool, voice-to-text). Run extraction incrementally per new message. Store mentions in a database, and schedule the brief for 7:30 AM each day. The reconciliation code does not change.
