# Denver Storm Rebooking: service and agent page

This repo is a rebooking service and a one-screen agent page for the bookings the Denver snowstorm cancelled (November 2026).

For each waiting booking, the service suggests one rebooking. An OpenRouter model chooses between the options the code has already checked and writes the reason. The agent reads everything on one screen and clicks **Confirm**. The page never books anything: Confirm records the agent's decision, and the booking itself is made in Southwest's own systems.

## Links

| Item | Where |
|---|---|
| Minutes readout (Google Doc, anyone with the link can view) | [Agent Minutes Readout: Denver Storm Rebooking](https://docs.google.com/document/d/18n0E2TSma6FDDtdasCKJ9cGvj7lD0jrmdVF8JdnIqIA/edit?usp=sharing) |
| Rules the suggestions follow | [SPEC.md](SPEC.md) |
| Claude Code prompts, and changes made to Claude Code's output | [BUILD_PROMPT.md](BUILD_PROMPT.md) |
| Open questions and assumptions | [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md) |

## Screenshot: family of four, split and confirmed

![BKG-10050 confirmed as split_party_confirm](docs/split_party_confirmed.png)

BKG-10050 is a party of 4 to PHX. Its earliest valid flight, WN1028, has 7 open seats but only 3 side by side. The suggestion is a split: the lead passenger and 2 others sit together on WN1028 (18 Nov, 18:20), and the fourth passenger flies on WN1056 (19 Nov, 13:25).

## Running locally

You need Python 3.12 or later and a browser. The page loads React from esm.sh, so there's no Node build step.

```
cp .env.example .env                    # fill in the values listed below
pip install -r requirements.txt
python scripts/load_data.py             # once: loads data/*.csv into Supabase
python scripts/check_setup.py           # OK/FAIL for the tables, the key and the model
python -m uvicorn app.main:app --port 8765
curl -X POST http://127.0.0.1:8765/api/suggestions/run   # asks the model and stores one suggestion per booking
```

Then open http://127.0.0.1:8765. The same process serves the page and the API. API docs are at `/docs`.

To set up Supabase, run [`supabase/schema.sql`](supabase/schema.sql) in the project's SQL Editor.

| Endpoint | What it does |
|---|---|
| `GET /api/bookings` | Every booking with its stored suggestion, newest `cancellation_time` first. The page lists those with `confirmed_at` empty |
| `POST /api/bookings/{booking_id}/confirm` | Records the agent's confirmation. The booking then leaves the waiting list |
| `POST /api/suggestions/run` | Suggests for every waiting booking and saves the results to `rebooking_suggestions`. Add `?use_model=false` for rules only |

## Environment values

Only the names are listed here. The real values go in `.env`, which is git-ignored.

| Name | What |
|---|---|
| `SUPABASE_URL` | Supabase project URL |
| `SUPABASE_SECRET_KEY` | Supabase secret key (`sb_secret_...`), used only on the server |
| `OPENROUTER_API_KEY` | OpenRouter API key |
| `OPENROUTER_MODEL` | OpenRouter model id, for example `z-ai/glm-5.3:free` (free tier: 50 requests a day; a full run is about 14 calls) |

## How a suggestion is made

1. **Code filters the flights** ([`app/rebooking.py`](app/rebooking.py)). A flight is only used if:
   - it has the same airports,
   - it isn't cancelled,
   - it departs at or after `earliest_acceptable_departure` and between 18 and 23 Nov,
   - and it has enough seats left.

   Seats are shared across bookings, earliest acceptable departure first.
2. **Code builds the seating options** (SPEC.md section 6):
   - `ready_to_confirm`: everyone side by side on one flight.
   - `split_party_confirm`: the largest block, lead passenger included, sits together on the earliest flight, and the rest go on the next valid flight.
   - `no_option_found`: nothing works, so the booking goes to Revenue Management (H-1).
3. **The model chooses and explains** ([`app/main.py`](app/main.py)). Bookings go to OpenRouter 10 at a time. The model may only choose one of the built options, and it writes the short reason. Anything else is rejected, and the rules' reason is shown, labelled as such.
4. **The waiver is applied.** `waiver_eligible = true` means no fare difference and no fee, plus the doc line `STORM WAIVER DEN NOV26`. Other bookings keep their `fare_class` rules, and the agent quotes any difference first.

## Tests

```
python -m pytest -q
```

21 checks run on the CSVs, with no network calls. They include:
- **BKG-10050** splits into 3 on WN1028 and 1 on WN1056.
- **No party** is put on a flight with fewer adjacent seats than its group.
- **No flight** is given more seats than it has.
- **Every suggested flight** passes F-1 to F-4.
- **The model** can't choose outside the options or turn a split into one flight.

## Secrets

The repo contains no Supabase or OpenRouter keys. `.env` is in `.gitignore`, and `.env.example` has names only.

## Data notes

- `data/flight_seat_availability.csv` ends mid-row at `WN1154`, so the loader skips that row. Flights only run to 21 Nov.
- 9 bookings are `no_option_found` because the earlier bookings take the remaining seats.
