# Rebooking Suggestion Service

Suggests one rebooking for each booking cancelled by the Denver snowstorm (November 2026). It's built from [REBOOKING_SPEC.md](REBOOKING_SPEC.md), and rule IDs like F-4 or S-2 in the code refer to it. The Claude Code prompt that built it is in [BUILD_PROMPT.md](BUILD_PROMPT.md).

## Hand-in

| Task | Where |
|---|---|
| Create the database and model keys | [`supabase/schema.sql`](supabase/schema.sql), [`scripts/load_data.py`](scripts/load_data.py), [`scripts/check_setup.py`](scripts/check_setup.py), [`.env.example`](.env.example) |
| Find the flights each rebooking can use | [`app/rebooking.py`](app/rebooking.py) (`passes_rules`, `seating_options`), tested in [`tests/test_rebooking.py`](tests/test_rebooking.py) |
| Write the prompt that builds the service | [BUILD_PROMPT.md](BUILD_PROMPT.md). This is the Claude Code prompt, which is different from `SYSTEM_PROMPT` in `app/main.py`, the OpenRouter model's prompt |

## How it works

1. **Rules in code** ([`app/rebooking.py`](app/rebooking.py)). For each booking, a flight is usable only if:
   - it has the same airports (F-2),
   - it isn't cancelled (F-3),
   - it departs at or after `earliest_acceptable_departure` (F-4),
   - it departs 18–23 Nov (F-1),
   - and it has enough open seats.

   Delayed and weather-risk flights are flagged (F-6).
2. **Seating ladder** (section 6):
   - S-1: everyone together on the earliest flight.
   - S-2: the same flight, seated apart.
   - S-3: together on a later flight.
   - S-4: split across at most two flights, only if no single flight fits.
   - Otherwise, hand off to Revenue Management (H-1).
3. **Model picks, code checks** ([`app/main.py`](app/main.py)). When there's a real choice, meaning two options and either a trade-off, a flag or an agent note, the OpenRouter model chooses between the checked options only. A reply naming anything else is rejected, and the rules' earliest option stands. The model never sees other flights and never books.
4. **Shared seats.** A batch run goes in `earliest_acceptable_departure` order and subtracts seats as it assigns them, so two bookings never get the same seats.
5. **Every suggestion includes:**
   - the fare treatment (E-1 to E-4, or N-1),
   - the documentation lines (D-1 to D-3),
   - `requires_agent_confirmation: true`,
   - and the checks the agent must make (A-1 to A-4).

## Setup

**1. Supabase:**
- Create a project.
- In SQL Editor, run [`supabase/schema.sql`](supabase/schema.sql).
- Copy the Project URL and a secret key (`sb_secret_...`).

**2. OpenRouter:**
- Create an API key.
- `z-ai/glm-5.3:free` works on a $0 account, which allows about 50 free requests a day and 20 a minute. The service only calls the model for bookings with a real choice (50 of 140), and it waits and retries on rate limits.

**3. Local:**
```
cp .env.example .env              # fill in the four values
pip install -r requirements.txt
python scripts/load_data.py       # loads data/*.csv into Supabase
python scripts/check_setup.py     # OK/FAIL for tables, key and model
```

`.env` is in `.gitignore`. Keys never go in the repo or the logs.

## Run

```
python -m uvicorn app.main:app --port 8765
```

| Endpoint | What it does |
|---|---|
| `GET /bookings/{booking_id}/suggestion` | One booking, against current open seats. `?use_model=false` uses the rules only |
| `POST /suggestions/run` | All 140 bookings with shared seats; saves to the `rebooking_suggestions` table |

Interactive docs: http://127.0.0.1:8765/docs

## Tests

```
python -m pytest -q
```

The tests run on the CSVs, with no network calls. They cover the spec's acceptance checks plus these real cases:
- **BKG-10023** (4 to HOU) gets S-2 on WN1020, because no DEN–HOU flight has 4 adjacent seats.
- **BKG-10050** (4 to PHX) gets S-2 on WN1028, offered beside S-3 on WN1136.
- **WN1092** is never given more than its 4 seats.
- A model reply naming a flight outside the options is rejected.

## Data

| File | Rows | Notes |
|---|---|---|
| `data/cancelled_bookings_denver_storm.csv` | 140 | Cancelled bookings queue |
| `data/flight_seat_availability.csv` | 153 loaded | The source file ends mid-row at `WN1154`, so the loader skips that row. Flights only run to 21 Nov |

Assumptions and gaps are listed in [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md).
