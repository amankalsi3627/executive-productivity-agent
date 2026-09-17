# AI tools used

| Tool | How it was used |
|---|---|
| **Claude (Anthropic), chat** | Read the brief and data pack, identified the traps, proposed the architecture, and wrote the engine, Streamlit app, tests, docs and slides. All output was reviewed and run. |
| **Claude, as the extraction model** | Produced `data/mentions.json` (items + mentions with verbatim quotes), using the prompt in `scripts/extraction_prompt.txt`. Every quote is machine-checked against the sources by `pytest`. The snapshot was reviewed line by line against the PDF. |
| **Claude API (optional at runtime)** | `scripts/extract.py` re-runs extraction live with validation and one self-correction retry. `python cli.py ask --llm` phrases answers from the reconciled ledger only. |
| **Python standard library** | The agent core (`agent/`) needs no third-party packages. `urllib` is used for the optional API calls. |
| **Streamlit + Altair** | Web app and the week timeline chart. |
| **pytest** | 20 tests. |
| **Playwright (headless Chromium)** | Visual QA screenshots of the app on desktop and mobile. |

**What was *not* delegated to the LLM:** deciding deadlines, overdue status, deduplication, conflict detection or ownership. That is deterministic Python, so it is explainable in the interview and covered by tests.
