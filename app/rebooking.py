"""Rebooking rules from SPEC.md, as plain functions with no I/O.

Rule IDs (F-1, S-2, ...) refer to SPEC.md at the repo root.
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
        "open_seats_total": int(flight["open_seats_total"]),
        "open_seats_adjacent_max": int(flight["open_seats_adjacent_max"]),
        "seats": seats,
        "flags": flags,  # F-6
    }


def option(step, legs, together, largest_block):
    return {"ladder_step": step, "legs": legs, "seated_together": together, "largest_adjacent_block": largest_block}


def seating_options(booking, flights, seats_left):
    """Party seating ladder (SPEC.md section 6). Options best first; the model may only choose among them.
    [] means no_option_found (H-1)."""
    party = int(booking["party_size"])
    valid = sorted((f for f in flights if passes_rules(booking, f) and seats_left[f["flight_no"]] > 0),
                   key=lambda f: dt(f["departure_datetime"]))
    fits = [f for f in valid if seats_left[f["flight_no"]] >= party]  # F-5
    together = [f for f in fits if adjacent(f, seats_left) >= party]

    if fits and together and together[0] is fits[0]:  # S-1, with the next together flight for the model to weigh
        return [option("S-1", [leg(f, party)], True, adjacent(f, seats_left)) for f in together[:2]]

    if fits:
        # S-2: the earliest flight can't seat everyone side by side. Never put the whole party on it (handoff
        # criteria): the largest block, lead passenger included, sits together on it and the rest sit together
        # on the next valid flight (side by side if any flight allows it).
        first = fits[0]
        k = max(1, min(adjacent(first, seats_left), party - 1))
        others = [f for f in valid if f is not first and seats_left[f["flight_no"]] >= party - k]
        rest = next((f for f in others if adjacent(f, seats_left) >= party - k), others[0] if others else None)
        if rest:
            return [option("S-2", [leg(first, k), leg(rest, party - k)], True, k)]
        if together:  # S-3: no flight for the rest, so everyone together on a later flight
            return [option("S-3", [leg(together[0], party)], True, adjacent(together[0], seats_left))]
        return []  # H-1: a party is never seated apart on one flight

    # S-4: no single flight has seats for everyone. Split across at most two flights, like Rosalind's family
    # (3 + dad). Ages aren't in the data (OQ-3), so a three-way split could leave a child alone (G-1).
    for j, later in enumerate(valid):  # the whole party arrives as early as possible
        for first in valid[:j]:
            big = seats_left[first["flight_no"]]
            if big + seats_left[later["flight_no"]] >= party:
                big = min(big, party - 1)
                return [option("S-4", [leg(first, big), leg(later, party - big)], False,
                               max(adjacent(first, seats_left), adjacent(later, seats_left)))]
    return []  # H-1


def status(chosen):
    if chosen is None:
        return "no_option_found"
    return "split_party_confirm" if len(chosen["legs"]) > 1 else "ready_to_confirm"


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
        checks.append(f"A-2: family agrees to the {groups} split and picks who flies when; the lead passenger is in the "
                      "first group, and every child and infant flies with an adult (G-1)")
    if not true(booking["waiver_eligible"]):
        checks.append("A-3: quote the fare difference and get the customer's OK before collecting")
    if any(leg["flags"] for leg in chosen["legs"]):
        checks.append("A-4: customer accepts a delayed or weather-risk flight")
    return checks


def build_suggestion(booking, options, chosen, reason, picked_by):
    base = {"booking_id": booking["booking_id"], "party_size": int(booking["party_size"]),
            "route": f"{booking['origin_airport']}-{booking['destination_airport']}",
            "waiver_eligible": true(booking["waiver_eligible"]), "agent_note": booking.get("agent_note") or None,
            "status": status(chosen), "requires_agent_confirmation": True}
    if chosen is None:  # H-1
        return {**base, "handoff": {"to": "Revenue Management", "rule": "H-1",
                "reason": "No flight met the rules: none passes F-1 to F-4 with open seats for this party, "
                          "on one flight or split across two"}}
    eligible = base["waiver_eligible"]
    return {**base, "suggestion": chosen, "alternative": next((o for o in options if o is not chosen), None),
            "picked_by": picked_by, "reason": reason, "fare": fare(booking, chosen),
            "documentation_lines": [f"{DOC_LINE} {booking['booking_id']}" for _ in chosen["legs"]] if eligible else [],  # D-1, D-2, D-3
            "agent_must_confirm": agent_checks(booking, chosen)}


def pick_from_reply(options, data):
    """Accept the model's choice only if it names one of the options. `data` is the model's item for this
    booking: {"flight_no", "ladder_step", "reason"}. Returns (option, reason) or None."""
    try:
        for o in options:
            if o["ladder_step"] == data["ladder_step"] and o["legs"][0]["flight_no"] == data["flight_no"]:
                reason = str(data.get("reason") or "").strip()[:300]
                return (o, reason) if reason else None
    except (KeyError, TypeError):
        pass
    return None


def parse_items(reply):
    """The model replies with a JSON list of items; return {booking_id: item}. Junk gives {}."""
    try:
        items = json.loads(re.search(r"\[.*\]", reply or "", re.S).group(0))
        return {i["booking_id"]: i for i in items if isinstance(i, dict) and "booking_id" in i}
    except (AttributeError, TypeError, ValueError):
        return {}


def default_reason(chosen):
    legs = chosen["legs"]
    if len(legs) > 1:
        return (f"No flight seats the whole party side by side in time; {legs[0]['seats']} together on "
                f"{legs[0]['flight_no']} and {legs[1]['seats']} on {legs[1]['flight_no']}.")
    return f"Earliest valid flight with the party seated together: {legs[0]['flight_no']} at {legs[0]['departure_datetime']}."


def take(seats_left, chosen, sign=1):
    for l in chosen["legs"] if chosen else []:
        seats_left[l["flight_no"]] -= sign * l["seats"]


def has_seats(seats_left, chosen):
    return all(seats_left[l["flight_no"]] >= l["seats"] for l in chosen["legs"])


def run_all(bookings, flights, pick=None, seats_left=None, chunk=10):
    """Suggest for every booking, earliest departure first, sharing one seat count.
    `pick(batch)` gets [(booking, options)] for up to `chunk` bookings (small calls fit a low OpenRouter balance) and returns the model's reply text.
    The model's choice is kept only if it is one of the options and still has the seats."""
    if seats_left is None:
        seats_left = {f["flight_no"]: int(f["open_seats_total"]) for f in flights}
    order = sorted(bookings, key=lambda b: (dt(b["earliest_acceptable_departure"]), b["booking_id"]))
    results = []
    for i in range(0, len(order), chunk):
        batch = []
        for b in order[i:i + chunk]:
            options = seating_options(b, flights, seats_left)
            take(seats_left, options[0] if options else None)  # hold the rules' choice while the model thinks
            batch.append((b, options))
        asked = [(b, o) for b, o in batch if o]
        items = parse_items(pick(asked)) if pick and asked else {}
        for b, options in batch:
            if not options:
                results.append(build_suggestion(b, options, None, None, None))
                continue
            chosen, reason, picked_by = options[0], default_reason(options[0]), "rules"
            if pick:
                got = pick_from_reply(options, items.get(b["booking_id"]))
                take(seats_left, chosen, -1)
                if got and has_seats(seats_left, got[0]):
                    (chosen, reason), picked_by = got, "model"
                else:
                    picked_by = "rules (model reply missing or rejected)"
                take(seats_left, chosen)
            results.append(build_suggestion(b, options, chosen, reason, picked_by))
    return results


def suggest(booking, flights, seats_left, pick=None):
    """One booking against `seats_left`."""
    return run_all([booking], flights, pick, seats_left)[0]
