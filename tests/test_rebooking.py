"""Spec acceptance checks and real cases, run on the CSVs in data/ (no network)."""
import csv
import json
from collections import Counter
from pathlib import Path

from app.rebooking import dt, passes_rules, run_all, seating_options, suggest

DATA = Path(__file__).resolve().parent.parent / "data"


def load(name):
    with open(DATA / name, encoding="utf-8", newline="") as f:
        return [r for r in csv.DictReader(f) if None not in r.values()]  # skips the cut-off WN1154 row


BOOKINGS = {b["booking_id"]: b for b in load("cancelled_bookings_denver_storm.csv")}
FLIGHTS = load("flight_seat_availability.csv")
SEATS = {f["flight_no"]: int(f["open_seats_total"]) for f in FLIGHTS}
RESULTS = {s["booking_id"]: s for s in run_all(BOOKINGS.values(), FLIGHTS)}


def flight(no, **changes):
    return {**next(f for f in FLIGHTS if f["flight_no"] == no), **changes}


def one(booking_id, flights=FLIGHTS, pick=None):
    return suggest(BOOKINGS[booking_id], flights, {f["flight_no"]: int(f["open_seats_total"]) for f in flights}, pick)


# --- real cases and the handoff criteria ------------------------------------------------------

def legs(s):
    return [(l["flight_no"], l["seats"]) for l in s.get("suggestion", {}).get("legs", [])]


def test_bkg_10050_family_of_4_splits_3_together_on_wn1028_and_1_on_the_next_phx_flight():
    s = one("BKG-10050")  # earliest flight WN1028 has 4 open seats, only 3 side by side
    assert s["status"] == "split_party_confirm"
    assert legs(s) == [("WN1028", 3), ("WN1056", 1)]
    assert s["suggestion"]["legs"][0]["open_seats_adjacent_max"] == 3
    assert any(c.startswith("A-2") and "lead passenger" in c for c in s["agent_must_confirm"])


def test_bkg_10023_party_of_4_to_hou_splits_2_and_2():
    assert legs(one("BKG-10023")) == [("WN1020", 2), ("WN1046", 2)]


def test_a_party_is_never_put_on_a_flight_with_fewer_seats_side_by_side_than_the_group():
    for s in RESULTS.values():
        if s["status"] != "no_option_found":
            first = s["suggestion"]["legs"][0]
            assert first["seats"] <= first["open_seats_adjacent_max"] or s["suggestion"]["ladder_step"] == "S-4"


def test_no_flight_is_given_more_seats_than_it_has():
    used = Counter()
    for s in RESULTS.values():
        for flight_no, seats in legs(s):
            used[flight_no] += seats
    assert all(used[no] <= SEATS[no] for no in used)
    assert used["WN1092"] <= 4  # the four MCO families can't all get it


def test_every_suggested_flight_passes_f1_to_f4():
    by_no = {f["flight_no"]: f for f in FLIGHTS}
    for s in RESULTS.values():
        for flight_no, _ in legs(s):
            assert passes_rules(BOOKINGS[s["booking_id"]], by_no[flight_no])


def test_every_booking_gets_exactly_one_status():
    assert len(RESULTS) == 140
    assert {s["status"] for s in RESULTS.values()} == {"ready_to_confirm", "split_party_confirm", "no_option_found"}
    assert all(s["requires_agent_confirmation"] for s in RESULTS.values())
    assert all(len(legs(s)) == (s["status"] == "split_party_confirm") + 1 for s in RESULTS.values() if s["status"] != "no_option_found")


# --- spec acceptance checks -------------------------------------------------------------------

def test_ac1_ac2_window_is_18_to_23_nov():
    b = BOOKINGS["BKG-10023"]
    assert not passes_rules(b, flight("WN1020", departure_datetime="2026-11-17T14:50"))
    assert not passes_rules(b, flight("WN1020", departure_datetime="2026-11-24T14:50"))
    assert passes_rules(b, flight("WN1020", departure_datetime="2026-11-23T23:59"))


def test_ac3_other_airport_is_never_used():
    assert not passes_rules(BOOKINGS["BKG-10023"], flight("WN1020", destination_airport="DAL"))


def test_ac4_cancelled_only_option_hands_off_to_revenue_management():
    s = one("BKG-10023", [flight("WN1020", flight_status="cancelled")])
    assert s["status"] == "no_option_found" and s["handoff"]["rule"] == "H-1"


def test_ac5_delayed_flight_is_flagged_for_the_agent():
    s = one("BKG-10023", [flight("WN1020", flight_status="delayed", open_seats_adjacent_max="4")])
    assert "delayed" in s["suggestion"]["legs"][0]["flags"]
    assert any(c.startswith("A-4") for c in s["agent_must_confirm"])


def test_ac6_one_minute_before_earliest_departure_is_never_shown():
    b = BOOKINGS["BKG-10023"]  # earliest 2026-11-18T10:30
    assert not passes_rules(b, flight("WN1020", departure_datetime="2026-11-18T10:29"))
    assert passes_rules(b, flight("WN1020", departure_datetime="2026-11-18T10:30"))


def test_ac7_earliest_valid_flight_is_suggested():
    s = RESULTS["BKG-10063"]  # solo LAS-DEN
    valid = [f for f in FLIGHTS if passes_rules(BOOKINGS["BKG-10063"], f) and int(f["open_seats_total"]) >= 1]
    assert s["suggestion"]["legs"][0]["flight_no"] == min(valid, key=lambda f: dt(f["departure_datetime"]))["flight_no"]


def test_ac8_eligible_booking_has_no_fare_difference_and_a_doc_line_per_flight():
    s = RESULTS["BKG-10023"]
    assert s["fare"]["fare_difference_usd"] == 0 and s["fare"]["change_fee_usd"] == 0
    assert s["fare"]["fare_paid_usd"] == 1072.0
    assert s["documentation_lines"] == ["STORM WAIVER DEN NOV26 BKG-10023"] * 2  # D-2: one per flight of the split


def test_ac10_ac16_non_covered_booking_quotes_fare_and_gets_no_doc_line():
    s = RESULTS["BKG-10007"]  # Business Select, waiver_eligible false
    assert s["fare"]["waiver_applies"] is False and s["documentation_lines"] == []
    assert any(c.startswith("A-3") for c in s["agent_must_confirm"])


def test_ac14_ac15_split_when_no_single_flight_fits():
    small = [flight("WN1020", open_seats_total="2", open_seats_adjacent_max="2"),
             flight("WN1086", open_seats_total="2", open_seats_adjacent_max="2")]
    s = one("BKG-10023", small)
    assert s["suggestion"]["ladder_step"] == "S-4"
    assert [(l["flight_no"], l["seats"]) for l in s["suggestion"]["legs"]] == [("WN1020", 2), ("WN1086", 2)]
    assert len(s["documentation_lines"]) == 2  # D-2: one per rebooked flight
    assert any(c.startswith("A-2") for c in s["agent_must_confirm"])


def test_split_never_uses_more_than_two_flights():
    tiny = [flight(no, open_seats_total="1", open_seats_adjacent_max="1") for no in ("WN1020", "WN1086", "WN1126", "WN1140")]
    s = one("BKG-10023", tiny)  # 4 people, 1 seat per flight: only a 1+1+1+1 split would work
    assert s["status"] == "no_option_found" and s["handoff"]["rule"] == "H-1"
    assert all(len(r.get("suggestion", {}).get("legs", [])) <= 2 for r in RESULTS.values())


# --- the model only picks from checked options -------------------------------------------------

def model(**item):
    return lambda batch: json.dumps([{"reason": "Suggested for this party.", **item}])


def test_model_choice_outside_the_options_is_rejected():
    s = one("BKG-10001", pick=model(booking_id="BKG-10001", flight_no="WN9999", ladder_step="S-1"))
    assert s["picked_by"] == "rules (model reply missing or rejected)" and legs(s) == [("WN1028", 2)]


def test_model_can_pick_the_second_option_and_its_reason_is_shown():
    second = seating_options(BOOKINGS["BKG-10001"], FLIGHTS, dict(SEATS))[1]["legs"][0]["flight_no"]
    s = one("BKG-10001", pick=model(booking_id="BKG-10001", flight_no=second, ladder_step="S-1", reason="Lands earlier."))
    assert (s["picked_by"], legs(s)[0][0], s["reason"]) == ("model", second, "Lands earlier.")


def test_model_writes_the_reason_for_a_split_and_cannot_turn_it_into_one_flight():
    s = one("BKG-10050", pick=model(booking_id="BKG-10050", flight_no="WN1028", ladder_step="S-2", reason="Three sit together."))
    assert (s["picked_by"], s["status"], s["reason"]) == ("model", "split_party_confirm", "Three sit together.")
    s = one("BKG-10050", pick=model(booking_id="BKG-10050", flight_no="WN1136", ladder_step="S-3"))
    assert s["status"] == "split_party_confirm" and s["picked_by"].startswith("rules")


def test_model_failure_falls_back_to_the_rules():
    s = one("BKG-10050", pick=lambda batch: None)
    assert legs(s) == [("WN1028", 3), ("WN1056", 1)] and s["reason"]


def test_model_gets_every_booking_with_an_option_in_batches():
    sizes = []
    run_all(BOOKINGS.values(), FLIGHTS, pick=lambda batch: sizes.append(len(batch)))
    assert max(sizes) <= 20 and sum(sizes) == sum(s["status"] != "no_option_found" for s in RESULTS.values())
