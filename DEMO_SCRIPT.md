# Demo video script (about 4 minutes)

Before recording, run `streamlit run app.py`, or open your Streamlit Cloud link.

1. **Frame it (20 s).** "Arjun's week arrives as a transcript, 25 emails, 4 calendars and 2 voice notes. The agent turns that into a brief, and every claim links to its source."
2. **Timeline (30 s).** Click the **Mon after sync** pill. Only the meeting has arrived: 2 actions, 2 waiting items, and the lease already flagged as unowned. Point out the Thursday clash visible from Neha's calendar.
3. **Mon afternoon (30 s).** Raghav asked for the list "today", but Arjun committed to Tuesday, so a gap is flagged. Divya's "Thursday as discussed" is flagged as a slip. Priya is waiting on Arjun.
4. **Thu morning (60 s).** The vendor list is overdue with a missed earlier deadline. Open **How I know** to show 7 sources merged into one item. The lease is due tomorrow with no owner. The 9:30 review clashes with board prep and is missing from the calendar. Pick `E2-4` in the sidebar to show the highlighted quote.
5. **Ask (60 s).** Switch to **💬 Ask** and ask: "What did I promise Raghav?" → "What needs action today?" → "Do I still owe Priya a time?" (the voice note is shown as superseded) → "Who owns the Mumbai lease?" (a suggestion, not an assignment) → type "What's the weather?" (refused).
6. **Fri after close (20 s).** The lease is past its deadline and still unowned. The variance review shows as "can't verify", not a fake "overdue".
7. **Under the hood (40 s).** In a terminal, run `pytest` (20 passed). Show `data/mentions.json` with its quotes, and `python cli.py ask "What needs action today?"`. Close on the architecture slide.
