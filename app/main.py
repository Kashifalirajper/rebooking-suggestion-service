"""FastAPI service: suggests one rebooking per cancelled booking and serves the agent page.

Run from the repo root:  python -m uvicorn app.main:app --port 8765   then open http://127.0.0.1:8765
"""
import json
import os
import time
from datetime import datetime, timezone

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from app.rebooking import dt, run_all
from app.supabase_rest import rest

app = FastAPI(title="Rebooking Suggestion Service")

SYSTEM_PROMPT = """You help Southwest contact center agents rebook parties whose flights were cancelled by the Denver storm.
You get a list of bookings. Each has one or two options that already pass every flight, seat and fare rule.
For each booking, choose one of its options and write the short reason the agent sees before clicking Confirm.
Weigh the agent note (for example "must sit together", "land before 9pm local", "at the gate now"), how much sooner
an option leaves, and any delayed or weather_risk flag. A split option keeps the lead passenger in the first group.
Never invent a flight or change the seat counts. Nothing is booked yet: the agent confirms with the customer, so write
the reason as a suggestion, never as "I'm booking you". Keep each reason under 30 words. Name flights with their date
and time (for example "WN1028, 18 Nov 18:20"), never "today" or "tonight", and don't mention how many options there were.
Reply with a JSON list only, one item per booking:
[{"booking_id": "...", "flight_no": "<first flight_no of the chosen option>", "ladder_step": "<its ladder_step>",
"reason": "..."}]"""
BOOKING_FIELDS = ("booking_id", "party_size", "fare_class", "waiver_eligible", "travels_with_infant",
                  "earliest_acceptable_departure", "agent_note")


def select(table, **params):
    url, headers = rest(table)
    r = httpx.get(url, params={"select": "*", **params}, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()


def ask_model(batch):
    """Ask OpenRouter to choose for a batch of bookings. Any failure returns None, so the rules choose."""
    payload = [{"booking": {k: b.get(k) for k in BOOKING_FIELDS}, "options": o} for b, o in batch]
    body = {"model": os.environ["OPENROUTER_MODEL"], "temperature": 0, "max_tokens": 6000,  # free models reason before answering; 10 short reasons fit
            "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                         {"role": "user", "content": json.dumps(payload, default=str)}]}
    try:
        for _ in range(4):
            r = httpx.post("https://openrouter.ai/api/v1/chat/completions", json=body, timeout=180,
                           headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"})
            if r.status_code != 429:
                break
            # ponytail: fixed wait on rate limit (20 requests/min on new accounts); read X-RateLimit-Reset if it matters
            time.sleep(20)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]
    except (httpx.HTTPError, KeyError, IndexError, ValueError):
        return None


@app.get("/api/bookings")
def bookings():
    """Every cancelled booking with its stored suggestion, newest cancellation first.
    Waiting bookings have confirmed_at null; the page lists only those."""
    saved = {s["booking_id"]: s for s in select("rebooking_suggestions")}
    rows = [{**b, "suggestion": (saved.get(b["booking_id"]) or {}).get("suggestion"),
             "confirmed_at": (saved.get(b["booking_id"]) or {}).get("confirmed_at")}
            for b in select("cancelled_bookings")]
    return sorted(rows, key=lambda b: dt(b["cancellation_time"]), reverse=True)


@app.post("/api/bookings/{booking_id}/confirm")
def confirm(booking_id: str):
    """Records the agent's decision. The booking itself is made in Southwest's own systems."""
    url, headers = rest("rebooking_suggestions")
    r = httpx.patch(url, params={"booking_id": f"eq.{booking_id}", "confirmed_at": "is.null"}, timeout=30,
                    json={"confirmed_at": datetime.now(timezone.utc).isoformat()},
                    headers={**headers, "Prefer": "return=representation"})
    r.raise_for_status()
    if not r.json():
        raise HTTPException(409, f"{booking_id} has no waiting suggestion (already confirmed, or not run yet)")
    return {"booking_id": booking_id, "confirmed_at": r.json()[0]["confirmed_at"], "status": r.json()[0]["status"]}


@app.post("/api/suggestions/run")
def run_suggestions(use_model: bool = True):
    """Suggest for every waiting booking and save to rebooking_suggestions. Confirmed bookings keep their
    suggestion, and their seats stay taken."""
    flights = select("flight_seat_availability")
    seats_left = {f["flight_no"]: f["open_seats_total"] for f in flights}
    confirmed = select("rebooking_suggestions", confirmed_at="not.is.null")
    for row in confirmed:
        for l in (row["suggestion"].get("suggestion") or {}).get("legs", []):
            seats_left[l["flight_no"]] -= l["seats"]
    done = {row["booking_id"] for row in confirmed}
    waiting = [b for b in select("cancelled_bookings") if b["booking_id"] not in done]
    results = run_all(waiting, flights, ask_model if use_model else None, seats_left)
    url, headers = rest("rebooking_suggestions")
    rows = [{"booking_id": s["booking_id"], "status": s["status"],
             "ladder_step": s.get("suggestion", {}).get("ladder_step"),
             "flight_nos": ",".join(l["flight_no"] for l in s.get("suggestion", {}).get("legs", [])) or None,
             "picked_by": s.get("picked_by"), "suggestion": s, "created_at": datetime.now(timezone.utc).isoformat()}
            for s in results]
    r = httpx.post(url, params={"on_conflict": "booking_id"}, json=rows, timeout=60,
                   headers={**headers, "Prefer": "resolution=merge-duplicates,return=minimal"})
    r.raise_for_status()
    count = lambda key: {k: sum(key(s) == k for s in results) for k in {key(s) for s in results}}
    return {"bookings": len(results), "already_confirmed": len(done), "by_status": count(lambda s: s["status"]),
            "picked_by": count(lambda s: s.get("picked_by"))}


app.mount("/", StaticFiles(directory="web", html=True), name="page")
