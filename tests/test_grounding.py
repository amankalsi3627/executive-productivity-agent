"""Grounding: the extraction snapshot may only contain facts that exist verbatim in the data pack."""
import copy

from agent import load_extraction, load_pack, validate_extraction

PACK = load_pack()
EX = load_extraction()


def test_every_mention_cites_a_real_source_and_quotes_it_verbatim():
    assert validate_extraction(PACK, EX) == []


def test_validator_rejects_invented_quotes_unknown_sources_and_unknown_items():
    bad = copy.deepcopy(EX)
    bad["mentions"] += [
        {"item": "VENDOR_LIST", "source": "E1-2", "kind": "commit", "actor": "arjun", "quote": "I will send it Friday"},
        {"item": "VENDOR_LIST", "source": "E9-9", "kind": "chase", "actor": "raghav", "quote": "x"},
        {"item": "NOPE", "source": "E1-1", "kind": "chase", "actor": "raghav", "quote": "today"},
    ]
    assert len(validate_extraction(PACK, bad)) == 3


def test_validator_rejects_a_mention_attributed_to_the_wrong_person():
    bad = copy.deepcopy(EX)
    bad["mentions"].append({"item": "MUMBAI_LEASE", "source": "E5-3", "kind": "ownership_accept", "actor": "arjun", "quote": "Not on my end"})
    assert len(validate_extraction(PACK, bad)) == 1


def test_the_mumbai_lease_is_never_given_an_owner():
    lease = next(i for i in EX["items"] if i["id"] == "MUMBAI_LEASE")
    assert lease["owner"] is None
    assert not any(m["item"] == "MUMBAI_LEASE" and m["kind"] == "ownership_accept" for m in EX["mentions"])
