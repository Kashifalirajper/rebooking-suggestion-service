"""FastAPI service: suggests one rebooking per cancelled booking.

Run from the repo root:  python -m uvicorn app.main:app --reload
"""
import json
import os
import time

import httpx
from fastapi import FastAPI, HTTPException

from app.rebooking import run_all, suggest
from app.supabase_rest import rest

app = FastAPI(title="Rebooking Suggestion Service")

SYSTEM_PROMPT = """You help a Southwest contact center agent rebook a party whose flight was cancelled by the Denver storm.
You get the booking and two options that already pass every fare and flight rule. Pick the better one for this party.
Weigh the agent note (for example "must sit together", "land before 9pm local", "at the gate now"), how much sooner one
option leaves, whether the party sits together, and any delayed or weather-risk flags. Never invent another flight.
Nothing is booked yet: write the reason as a suggestion the agent offers, never as "I'm booking you".
Reply with JSON only: {"flight_no": "<first flight of your option>", "ladder_step": "<S-1|S-2|S-3|S-4>",
"reason": "<one sentence the agent can read to the customer>"}"""


def select(table, **params):
    url, headers = rest(table)
    r = httpx.get(url, params={"select": "*", **params}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def ask_model(booking, options):
    """Ask OpenRouter to choose between the checked options. Any failure returns None, so the rules pick."""
    keep = ("booking_id", "party_size", "fare_class", "waiver_eligible", "travels_with_infant",
            "earliest_acceptable_departure", "agent_note")
    body = {"model": os.environ["OPENROUTER_MODEL"], "temperature": 0, "max_tokens": 2000,  # room to reason before the JSON
            "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                         {"role": "user", "content": json.dumps({"booking": {k: booking.get(k) for k in keep},
                                                                 "options": options}, default=str)}]}
    try:
        for _ in range(4):
            r = httpx.post("https://openrouter.ai/api/v1/chat/completions", json=body, timeout=60,
                           headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"})
            if r.status_code != 429:
                break
            # ponytail: fixed wait on rate limit (new accounts get 20 requests/min); read X-RateLimit-Reset if it matters
            time.sleep(20)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]
    except (httpx.HTTPError, KeyError, IndexError, ValueError):
        return None


@app.get("/bookings/{booking_id}/suggestion")
def booking_suggestion(booking_id: str, use_model: bool = True):
    rows = select("cancelled_bookings", booking_id=f"eq.{booking_id}")
    if not rows:
        raise HTTPException(404, f"{booking_id} not found")
    flights = select("flight_seat_availability")
    seats_left = {f["flight_no"]: f["open_seats_total"] for f in flights}
    return suggest(rows[0], flights, seats_left, ask_model if use_model else None)


@app.post("/suggestions/run")
def run_suggestions(use_model: bool = True):
    results = run_all(select("cancelled_bookings"), select("flight_seat_availability"), ask_model if use_model else None)
    url, headers = rest("rebooking_suggestions")
    rows = [{"booking_id": s["booking_id"], "status": s["status"],
             "ladder_step": s.get("suggestion", {}).get("ladder_step"),
             "flight_nos": ",".join(l["flight_no"] for l in s.get("suggestion", {}).get("legs", [])) or None,
             "picked_by": s.get("picked_by"), "suggestion": s} for s in results]
    r = httpx.post(url, params={"on_conflict": "booking_id"}, json=rows, timeout=60,
                   headers={**headers, "Prefer": "resolution=merge-duplicates,return=minimal"})
    r.raise_for_status()
    counts = {}
    for s in results:
        key = s.get("suggestion", {}).get("ladder_step") or s["status"]
        counts[key] = counts.get(key, 0) + 1
    return {"bookings": len(results), "by_step": counts,
            "picked_by_model": sum(s.get("picked_by") == "model" for s in results), "saved_to": "rebooking_suggestions"}
