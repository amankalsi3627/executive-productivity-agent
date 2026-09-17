"""Behaviour tests: each one pins a trap in the data pack."""
from agent import answer, build_brief, build_ledger, load_extraction, load_pack
from agent.engine import find_item

PACK = load_pack()
EX = load_extraction()


def at(now):
    return build_ledger(PACK, EX, now)


def item(ledger, item_id):
    return find_item(ledger, item_id)


def flags(i, kind):
    return [f for f in i["flags"] if f["kind"] == kind]


def test_time_travel_hides_evidence_from_the_future():
    lg = at("2026-09-21T09:40")
    assert "E1-1" not in lg["known_sources"]
    assert item(lg, "VENDOR_LIST")["sources"] == ["MTG-03"]
    assert item(lg, "MERIDIAN_CALL")["status"] == "calendar"  # on the calendar, not yet agreed with Priya


def test_vendor_list_is_deduplicated_across_meeting_emails_and_voice_note():
    v = item(at("2026-09-25T09:00"), "VENDOR_LIST")
    assert v["sources"] == ["MTG-03", "E1-1", "E1-2", "VN-1", "E1-3", "E1-4", "E1-5"]
    assert v["type"] == "mine"


def test_vendor_list_goes_overdue_after_wed_noon_with_a_missed_earlier_deadline():
    assert item(at("2026-09-22T09:30"), "VENDOR_LIST")["status"] == "open"
    v = item(at("2026-09-23T12:01"), "VENDOR_LIST")
    assert v["status"] == "overdue"
    assert v["due"]["source"] == "E1-4"
    assert len(v["missed"]) == 1  # Tue EOD


def test_raghav_asking_for_today_on_monday_is_an_expectation_gap():
    assert len(flags(item(at("2026-09-21T10:00"), "VENDOR_LIST"), "gap")) == 1
    assert len(flags(item(at("2026-09-21T18:00"), "VENDOR_LIST"), "gap")) == 0


def test_meridian_closed_when_priya_confirmed_and_wednesday_voice_note_is_stale():
    lg = at("2026-09-23T09:00")
    m = item(lg, "MERIDIAN_TIME")
    assert m["status"] == "done"
    assert m["done"]["source"] == "E3-3"
    assert flags(m, "stale")[0]["source"] == "VN-2"
    assert all(i["id"] != "MERIDIAN_TIME" for i in build_brief(lg)["mine"])
    assert item(lg, "MERIDIAN_CALL")["status"] == "confirmed"


def test_on_monday_afternoon_priya_is_waiting_on_arjun():
    lg = at("2026-09-21T15:00")
    assert len(flags(item(lg, "MERIDIAN_TIME"), "waiting-on-you")) == 1
    assert any(r["source"] == "E3-1" for r in lg["replies"])
    assert not any(r["source"] == "E3-1" for r in at("2026-09-22T15:05")["replies"])


def test_divyas_thursday_as_discussed_slip_is_flagged_then_resolved():
    assert len(flags(item(at("2026-09-21T15:00"), "VARIANCE_REPORT"), "slip")) == 1
    r = item(at("2026-09-22T10:00"), "VARIANCE_REPORT")
    assert flags(r, "slip") == []
    assert r["due"]["text"] == "Wed evening"
    assert item(at("2026-09-23T18:05"), "VARIANCE_REPORT")["status"] == "done"


def test_variance_review_is_blocked_until_the_report_arrives():
    assert item(at("2026-09-23T12:00"), "VARIANCE_REVIEW")["status"] == "blocked"
    assert item(at("2026-09-23T18:30"), "VARIANCE_REVIEW")["status"] == "open"
    assert item(at("2026-09-24T10:00"), "VARIANCE_REVIEW")["status"] == "lapsed"  # can't be verified


def test_deck_is_waiting_on_neha_moves_to_thu_930_and_closes_on_delivery():
    d = item(at("2026-09-23T11:00"), "DECK")
    assert d["type"] == "waiting"
    assert d["due"]["text"] == "Thu 9:30 AM"
    assert item(at("2026-09-24T08:05"), "DECK")["status"] == "done"


def test_deck_review_clashes_with_board_prep_and_is_missing_from_arjuns_calendar():
    lg = at("2026-09-23T11:00")
    assert len(lg["conflicts"]) == 1
    c = lg["conflicts"][0]
    assert sorted([c["a"]["title"], c["b"]["title"]]) == ["Board Prep Session", "Q3 deck review with Neha"]
    assert next(e for e in lg["schedule"] if e["item_id"] == "DECK_REVIEW")["missing_from_cal"]


def test_mumbai_lease_stays_unowned_and_escalates_as_friday_nears():
    lg = at("2026-09-24T17:00")
    m = item(lg, "MUMBAI_LEASE")
    assert m["owner"] is None
    assert len(flags(m, "unowned")) == 1
    assert m["due"]["text"] == "Fri 25 Sep, end of day"
    a = next(x for x in build_brief(lg)["attention"] if x["item"] and x["item"]["id"] == "MUMBAI_LEASE")
    assert a["level"] == 1
    assert item(at("2026-09-25T18:30"), "MUMBAI_LEASE")["status"] == "overdue"


def test_raghavs_lease_question_stays_open_for_arjun_even_though_divya_answered():
    r = next(x for x in at("2026-09-23T10:00")["replies"] if x["source"] == "E5-2")
    assert r["others_replied"] == ["divya"]


def test_qa_what_did_i_promise_raghav():
    a = answer("What did I promise Raghav?", at("2026-09-24T08:30"))
    assert a["intent"] == "promises"
    assert "vendor list" in a["lines"][0]["text"]
    assert "MTG-03" in a["lines"][0]["sources"]


def test_qa_what_needs_action_today_leads_with_the_overdue_commitment():
    a = answer("What needs action today?", at("2026-09-24T08:30"))
    assert a["intent"] == "today"
    assert "overdue" in a["lines"][0]["text"]


def test_qa_out_of_scope_questions_are_refused_not_guessed():
    a = answer("What's the weather like?", at("2026-09-24T08:30"))
    assert a["intent"] == "unknown"
    assert a["grounded"] is False


def test_every_answer_line_cites_only_sources_that_exist():
    lg = at("2026-09-24T08:30")
    ids = {s["id"] for s in PACK["sources"]}
    for q in ["What needs action today?", "Who owns the Mumbai lease?", "Any conflicts?", "What changed on the vendor list?"]:
        for ln in answer(q, lg)["lines"]:
            assert all(s in ids for s in ln["sources"]), q
