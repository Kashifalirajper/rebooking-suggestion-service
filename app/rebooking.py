"""Rebooking rules from REBOOKING_SPEC.md, as plain functions with no I/O.

Rule IDs (F-1, S-2, ...) refer to the spec:
https://github.com/Kashifalirajper/rebooking-assistant-spec/blob/main/REBOOKING_SPEC.md
Rows can come from the CSVs (all strings) or from Supabase (typed); both work.
"""
import json
import re
from datetime import datetime

WINDOW_START, WINDOW_END = datetime(2026, 11, 18), datetime(2026, 11, 24)  # F-1: 18–23 Nov inclusive
DOC_LINE = "STORM WAIVER DEN NOV26"  # D-1


def dt(value):
    return datetime.fromisoformat(str(value))


def true(value):
    return value is True or str(value).lower() == "true"


def passes_rules(booking, flight):
    """F-1 to F-4: the rules every flight must pass, whatever the seats."""
    dep = dt(flight["departure_datetime"])
    return (
        (flight["origin_airport"], flight["destination_airport"]) == (booking["origin_airport"], booking["destination_airport"])  # F-2
        and flight["flight_status"] != "cancelled"  # F-3
        and dep >= dt(booking["earliest_acceptable_departure"])  # F-4
        and WINDOW_START <= dep < WINDOW_END  # F-1
    )


def adjacent(flight, seats_left):
    # ponytail: we only know the largest adjacent block, not the seat map. Once seats are taken,
    # assume the block shrinks to at most the seats left. Real seat maps would replace this.
    return min(int(flight["open_seats_adjacent_max"]), seats_left[flight["flight_no"]])


def leg(flight, seats):
    flags = []
    if flight["flight_status"] == "delayed":
        flags.append("delayed")
    if true(flight.get("weather_risk_flag")):
        flags.append("weather_risk")
    return {
        "flight_no": flight["flight_no"],
        "departure_datetime": str(flight["departure_datetime"]),
        "arrival_datetime": str(flight.get("arrival_datetime")),
        "seats": seats,
        "flags": flags,  # F-6
    }


def option(step, legs, together, largest_block):
    return {"ladder_step": step, "legs": legs, "seated_together": together, "largest_adjacent_block": largest_block}


def seating_options(booking, flights, seats_left):
    """Party seating ladder (section 6). Returns up to two options, best first, or [] if nothing fits."""
    party = int(booking["party_size"])
    valid = sorted((f for f in flights if passes_rules(booking, f) and seats_left[f["flight_no"]] > 0),
                   key=lambda f: dt(f["departure_datetime"]))
    fits = [f for f in valid if seats_left[f["flight_no"]] >= party]  # F-5

    if fits:
        first = fits[0]
        together = next((f for f in fits if adjacent(f, seats_left) >= party), None)
        if together is first:  # S-1
            opts = [option("S-1", [leg(first, party)], True, adjacent(first, seats_left))]
            later = next((f for f in fits if f is not first), None)
            if later:
                together_later = adjacent(later, seats_left) >= party
                opts.append(option("S-1" if together_later else "S-2", [leg(later, party)], together_later, adjacent(later, seats_left)))
            return opts
        opts = [option("S-2", [leg(first, party)], False, adjacent(first, seats_left))]  # same flight, seated apart
        if together:
            opts.append(option("S-3", [leg(together, party)], True, adjacent(together, seats_left)))
        return opts

    # S-4: no single flight takes everyone (G-2 holds by construction). Split across at most two flights, like
    # Rosalind's family (3 + dad), with the smaller group adults only (A-2). Ages aren't in the data (OQ-3), so a
    # three-way split could leave a child alone (G-1); those go to a handoff instead.
    for j, later in enumerate(valid):  # the whole party arrives as early as possible
        for first in valid[:j]:
            big = seats_left[first["flight_no"]]
            if big + seats_left[later["flight_no"]] >= party:
                big = min(big, party - 1)
                return [option("S-4", [leg(first, big), leg(later, party - big)], False,
                               max(adjacent(first, seats_left), adjacent(later, seats_left)))]
    return []  # H-1


def fare(booking, chosen):
    paid = float(booking["fare_paid_usd"])
    if true(booking["waiver_eligible"]):  # E-1 to E-4
        return {"waiver_applies": True, "fare_difference_usd": 0.0, "change_fee_usd": 0.0,
                "fare_paid_usd": paid, "rule": "Bulletin 3.1-3.4"}
    return {"waiver_applies": False, "fare_paid_usd": paid, "rule": "Bulletin 4.1",  # N-1
            "fare_difference": "collected if the open fare on the new flight is higher; agent quotes it before collecting"}


def agent_checks(booking, chosen):
    checks = ["A-1: customer accepts the suggested flight"]
    if len(chosen["legs"]) > 1:
        groups = " + ".join(str(l["seats"]) for l in chosen["legs"])
        checks.append(f"A-2: family agrees to the {groups} split and picks who flies when; every child and infant "
                      "flies with an adult (G-1), so a group with no adult can't be accepted")
    elif not chosen["seated_together"]:
        checks.append("A-2: family agrees to sit apart and picks who sits apart; every child and infant stays with an adult (G-1)")
    if not true(booking["waiver_eligible"]):
        checks.append("A-3: quote the fare difference and get the customer's OK before collecting")
    if any(leg["flags"] for leg in chosen["legs"]):
        checks.append("A-4: customer accepts a delayed or weather-risk flight")
    return checks


def build_suggestion(booking, options, chosen, reason, picked_by):
    base = {"booking_id": booking["booking_id"], "party_size": int(booking["party_size"]),
            "route": f"{booking['origin_airport']}-{booking['destination_airport']}",
            "agent_note": booking.get("agent_note") or None, "requires_agent_confirmation": True}
    if chosen is None:  # H-1
        return {**base, "status": "handoff", "handoff": {"to": "Revenue Management", "rule": "H-1",
                "reason": "No one flight, or split across two flights, passes F-1 to F-4 with open seats for this party"},
                "options": []}
    eligible = true(booking["waiver_eligible"])
    return {**base, "status": "suggested", "suggestion": chosen, "alternative": next((o for o in options if o is not chosen), None),
            "picked_by": picked_by, "reason": reason, "fare": fare(booking, chosen),
            "documentation_lines": [f"{DOC_LINE} {booking['booking_id']}" for _ in chosen["legs"]] if eligible else [],  # D-1, D-2, D-3
            "agent_must_confirm": agent_checks(booking, chosen)}


def pick_from_reply(options, reply):
    """Accept the model's choice only if it names one of the options. Returns (option, reason) or None."""
    try:
        data = json.loads(re.search(r"\{.*\}", reply or "", re.S).group(0))
        for o in options:
            if o["ladder_step"] == data["ladder_step"] and o["legs"][0]["flight_no"] == data["flight_no"]:
                return o, str(data.get("reason") or "")[:300]
    except (AttributeError, KeyError, TypeError, ValueError):
        pass
    return None


def default_reason(chosen):
    first = chosen["legs"][0]
    how = "together" if chosen["seated_together"] else f"seated apart (largest block {chosen['largest_adjacent_block']})"
    if chosen["ladder_step"] == "S-4":
        return f"No single flight fits the party; split across {', '.join(l['flight_no'] for l in chosen['legs'])}."
    return f"Earliest valid option: {first['flight_no']} at {first['departure_datetime']}, {how}."


def needs_model(booking, options):
    """A real choice: two options, and the first isn't simply 'everyone together on a clean flight' with no note."""
    if len(options) < 2:
        return False
    first = options[0]
    clean = first["ladder_step"] == "S-1" and not first["legs"][0]["flags"]
    return not clean or bool(booking.get("agent_note"))


def suggest(booking, flights, seats_left, pick=None):
    """Suggest one rebooking. `pick(booking, options)` asks the model when there's a real choice.
    Takes the chosen seats out of `seats_left` so later bookings in a run can't reuse them."""
    options = seating_options(booking, flights, seats_left)
    chosen, reason, picked_by = (options[0], default_reason(options[0]), "rules") if options else (None, None, None)
    if pick and needs_model(booking, options):
        got = pick_from_reply(options, pick(booking, options))
        if got:
            (chosen, reason), picked_by = got, "model"
        else:
            picked_by = "rules (model reply rejected)"
    if chosen:
        for l in chosen["legs"]:
            seats_left[l["flight_no"]] -= l["seats"]
    return build_suggestion(booking, options, chosen, reason, picked_by)


def run_all(bookings, flights, pick=None):
    """Suggest for every booking, earliest departure first, sharing one seat count."""
    seats_left = {f["flight_no"]: int(f["open_seats_total"]) for f in flights}
    order = sorted(bookings, key=lambda b: (dt(b["earliest_acceptable_departure"]), b["booking_id"]))
    return [suggest(b, flights, seats_left, pick) for b in order]
