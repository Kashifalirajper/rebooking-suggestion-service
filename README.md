# Rebooking Suggestion Service

Suggests one rebooking for each booking cancelled by the Denver snowstorm (November 2026). It's built from the spec in [rebooking-assistant-spec](https://github.com/Kashifalirajper/rebooking-assistant-spec/blob/main/REBOOKING_SPEC.md).

## Setup

**1. Supabase (database)**
1. Create a Supabase project.
2. Open SQL Editor, paste [`supabase/schema.sql`](supabase/schema.sql), and run it. This creates `cancelled_bookings` and `flight_seat_availability`.
3. Copy the Project URL and a secret key (`sb_secret_...`).

**2. OpenRouter (model key)**
1. Create an API key at openrouter.ai > Keys.
2. Pick a model id from openrouter.ai/models.

**3. Local config**
```
cp .env.example .env              # then fill in the four values
pip install -r requirements.txt
python scripts/load_data.py       # loads data/*.csv into Supabase
python scripts/check_setup.py     # OK/FAIL for both tables, the key and the model
```

`.env` is in `.gitignore`. Keys never go in the repo.

## Data

| File | Rows | Notes |
|---|---|---|
| `data/cancelled_bookings_denver_storm.csv` | 140 | Cancelled bookings queue |
| `data/flight_seat_availability.csv` | 153 loaded | Open seats, 18–21 Nov. The source file ends mid-row at `WN1154`, so the loader skips that row and reports it |

## Repo layout

```
data/          source CSVs
supabase/      schema.sql
scripts/       load_data.py, check_setup.py
```
