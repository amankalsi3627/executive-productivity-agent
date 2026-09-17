# Executive Productivity Agent (Assignment 1)

An agent that reads Arjun Malhotra's messy week (the Leadership Sync transcript, 25 emails, 4 calendars and 2 voice memos) and turns it into a **grounded daily brief** he can question.

Every statement links back to the exact source line it came from. The agent never invents an owner, a date or a task.

**Built with:** Python 3.9+, Streamlit (web app), pytest (tests). The core agent uses only the Python standard library.

**Live demo:** `<your Streamlit Cloud URL>`
**Demo video:** `<your Google Drive link>`

---

## Run it

```bash
# 1. create a virtual environment (optional but recommended)
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # Mac / Linux

# 2. install
pip install -r requirements.txt

# 3. start the web app  →  opens http://localhost:8501
streamlit run app.py
```

### Command line

```bash
python cli.py brief                                     # brief as of Thu 24 Sep, 8:30 AM
python cli.py brief --now 2026-09-23T12:30              # any moment in the week
python cli.py ask "What did I promise Raghav?"
python cli.py ask "What needs action today?" --now 2026-09-25T09:00
python cli.py week                                      # a morning brief for each day, Mon–Fri
pytest                                                  # 20 tests: grounding + every trap in the data pack
```

### Optional live LLM step (needs `ANTHROPIC_API_KEY`)

```bash
python scripts/extract.py --dry-run     # show the extraction prompt
python scripts/extract.py               # re-extract with Claude, validate, compare with the snapshot
python cli.py ask "..." --llm           # Claude phrases the answer from the reconciled ledger only
```

---

## What the assignment asked for, and where it lives

| Requirement | How the agent does it | Code |
|---|---|---|
| Identify Arjun's commitments | Extraction tags `commit` mentions where Arjun is the speaker or sender | `data/mentions.json`, `scripts/extract.py` |
| Separate "my actions" from "waiting on others" | Item type `mine` / `waiting` / `unowned` / `event` | `agent/engine.py` → `build_brief` |
| Detect deadlines and overdue items | Latest *agreed* deadline wins; missed deadlines are recorded; status is computed against the chosen "now" | `reconcile_action` |
| Deduplicate across sources | One item, many mentions. The vendor list is one item built from 7 sources | `reconcile_action` |
| Flag unclear ownership | `unowned` items keep `owner = None`; guesses and disclaimers are listed, never promoted to an owner | `reconcile_action`, `test_mumbai_lease_*` |
| Produce a daily brief | Needs attention, My actions, Replies owed, Waiting on others, No clear owner, Today, Closed, Things I noticed | `build_brief`, `app.py` |
| Answer questions | Intent router over the ledger ("What did I promise Raghav?", "What needs action today?", overdue, conflicts, replies, free time, topic history) | `agent/qa.py` |

### Traps in the data pack that the agent handles

- **Vendor list (Raghav).** Arjun promised it by Tue EOD. Raghav asked for Monday, then Arjun moved it to Tue morning, then to Wed morning "for sure". The agent flags Raghav's earlier ask as a gap, records the missed Tue deadline, and marks it **overdue from Wed 12 PM** with Raghav's chase still unanswered.
- **Meridian call (Priya).** The Wed 8:15 AM voice note says "I owe Priya a time", but Priya had already confirmed on Tuesday. The agent marks the note as **superseded** instead of creating a new task.
- **Deck review (Neha).** It is agreed for Thu 9:30 "before your board prep block", but board prep runs 9:00–10:00, and the review is only on Neha's calendar. The agent flags a **double-booking** and a **missing calendar entry**.
- **Variance report (Divya).** Her "Thursday morning … as discussed" contradicts the Wednesday evening she committed to in the sync. The agent flags an **unacknowledged slip**, clears it once she re-commits, and closes the item on Wed at 6 PM. Arjun's own review task stays **blocked** until the report arrives.
- **Mumbai lease.** Due Fri EOD. Divya only *guesses* Facilities, and Arjun and Divya disclaim it. The agent keeps it **unowned**, escalates it as Friday nears, and only *suggests* raising it at Friday's Facilities Check-in.
- **Replies owed.** Raghav's "has anyone confirmed…?" went to Arjun and Divya. Divya answered and Arjun didn't, so the agent keeps it open for Arjun.

## Project layout

```
agent/
  engine.py        reconciliation, deadlines, flags, schedule, conflicts, brief
  qa.py            question answering over the ledger
  validate.py      grounding checks (used by tests and by the live extractor)
  data.py          loads the JSON files
app.py             Streamlit web app
cli.py             command-line interface
data/
  sources.json     every input, verbatim, one record per line/email/note/calendar entry
  mentions.json    extraction snapshot: items + mentions (source id + verbatim quote)
scripts/
  extract.py              LLM extraction with validation and one self-correction retry
  extraction_prompt.txt   the prompt it uses
tests/             pytest suites
presentation/      10-slide deck, architecture diagram, screenshots
ARCHITECTURE.md  ASSUMPTIONS.md  AI_TOOLS.md  DEMO_SCRIPT.md
```

## Put it online (free) with Streamlit Community Cloud

1. Push this folder to a public GitHub repository.
2. Go to **share.streamlit.io**, sign in with GitHub, and click **Create app**.
3. Pick your repo, branch `main`, and main file `app.py`, then click **Deploy**.
4. You get a link like `https://<your-app>.streamlit.app`. Put it at the top of this README and in the PPT.
