# Claude Code prompts

This is the prompt given to Claude Code, inside this repo, to load the data and build the service.

> This is different from `SYSTEM_PROMPT` in `app/main.py`. That one is the prompt the running service sends to the OpenRouter model so it can choose between checked options.

## Prompt

> Build the rebooking suggestion service in this repo. Follow `SPEC.md` (at the repo root); every rule ID below refers to it.
>
> **Context already in place:**
> - Supabase tables `cancelled_bookings` (140 rows) and `flight_seat_availability` (153 rows) are loaded by `scripts/load_data.py`.
> - Keys are in `.env`: `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`.
> - Run `scripts/check_setup.py` first and stop if anything fails.
>
> **1. Filter in code, not in the model.** For each booking, a flight is usable only if:
> - it has the same origin and destination (F-2),
> - `flight_status` isn't `cancelled` (F-3),
> - `departure_datetime` ≥ `earliest_acceptable_departure` (F-4),
> - it departs 18–23 Nov (F-1),
> - and `open_seats_total` ≥ `party_size`.
>
> Flag `delayed` flights and `weather_risk_flag = true` (F-6).
>
> **2. Seating ladder in code (section 6), for each party:**
> - S-1: the earliest usable flight with `open_seats_adjacent_max` ≥ party size.
> - S-2: the earliest usable flight overall, with the party seated apart. Report the largest block available, and note that every child or infant must sit with an adult (G-1).
> - S-3: the earliest flight seating everyone together, if it's later than S-2.
> - S-4: a split across flights, only if no single usable flight fits the whole party (G-2).
>
> Return the first option that works, plus the next one, side by side. We have no seat maps, so never invent seat numbers.
>
> **3. Model picks, code checks.** Send the OpenRouter model (`OPENROUTER_MODEL`) the booking and only the candidate options from step 2. It returns JSON with `flight_no`, `ladder_step` and a one-line reason for the agent. Reject any choice that isn't in the candidate list and fall back to the earliest valid option. The model never sees other flights and never books anything.
>
> **4. Shared seats.** When running across all bookings, process them in order of `earliest_acceptable_departure` and subtract seats from each flight as they're assigned, so two bookings never get the same seats.
>
> **5. Fare and documentation.**
> - Eligible bookings: no fare difference, no fee, `fare_paid_usd` carries over (E-1 to E-4), and the line `STORM WAIVER DEN NOV26` plus the original booking is pre-filled on each flight (D-1, D-2).
> - Non-eligible bookings: flag that a fare difference may apply, with no doc line (N-1, D-3).
> - No usable flight: hand off to Revenue Management (H-1).
>
> **6. FastAPI endpoints:**
> - `GET /bookings/{booking_id}/suggestion`: one booking.
> - `POST /suggestions/run`: all bookings, with results saved to a new Supabase table `rebooking_suggestions` (add it to `supabase/schema.sql`).
>
> Every suggestion must include `requires_agent_confirmation: true` and the list of things the agent must confirm (A-1 to A-4).
>
> **7. Tests (pytest)** for the spec's acceptance checks, plus these real cases:
> - **BKG-10023 (party of 4, DEN–HOU):** S-2 on WN1020, 18 Nov 14:50. No split, since no DEN–HOU flight has 4 adjacent seats.
> - **BKG-10050 (party of 4, DEN–PHX):** S-2 on WN1028, 18 Nov 18:20 (3 adjacent), shown next to S-3 on WN1136, 21 Nov 13:25.
> - **WN1092:** never assigned to more than 4 seats across the MCO families.
>
> **Rules:**
> - Keys only come from `.env`. Never print, log or commit them.
> - Don't add fields, fare rules or flights that aren't in the data or the spec. Anything missing goes in `OPEN_QUESTIONS.md`.
> - Keep it small: one FastAPI app, plain functions, no extra frameworks.
> - Update the README with how to run it, and commit when the tests pass.

## What changed while building, and why

| Change | Why |
|---|---|
| S-4 splits use at most two flights | A three-way split (for example 2+1+1 for BKG-10030, which has two children) could leave a child flying alone. Ages aren't in the data, so two groups, like Rosalind's "3 + dad", is the safe limit. Anything else is handed off (H-1) |
| The model is only asked when there's a real choice: two options, and either a trade-off, a flag or an agent note (50 of 140 bookings) | This saves calls. A clean "everyone together on the earliest flight" with no note doesn't need a model |
| `OPENROUTER_MODEL` changed from `anthropic/claude-sonnet-5.5` to `z-ai/glm-5.3:free` | The free OpenRouter account has $0 credit (Sonnet calls returned 402). The free model chose correctly on BKG-10050 (S-3 on WN1136 because of "must sit together") |
| The model call retries on 429, and `max_tokens` is 2000 | New accounts get 20 requests a minute, and the model reasons before it answers. With 300 tokens, the reasoning used the whole budget and the reply came back empty |
| `SYSTEM_PROMPT` says "nothing is booked yet" | In an early run the model wrote "I'm booking you", but only the agent books (A-1) |

## Results

- 20 pytest checks pass (`python -m pytest -q`).
- A batch run gives every one of the 140 bookings a suggestion or a handoff:
  - 78 × S-1
  - 54 × S-2
  - 2 × S-4
  - 6 × Revenue Management handoff (H-1), because the flight file stops at 21 Nov.

---

# Agent page prompt (second Claude Code run)

Given to Claude Code in this repo, with `handoff_acceptance_criteria.md` open beside it.

> Build the agent rebooking page on top of the rebooking service in this repo. Follow the handoff acceptance criteria and `SPEC.md`.
>
> **Service:**
> 1. Give every booking exactly one suggestion with a `suggestion_status`:
>    - `ready_to_confirm`: one flight, everyone side by side.
>    - `split_party_confirm`: when the earliest valid flight has enough open seats but too few side by side, seat the largest block together on it (lead passenger included) and the rest on the next valid flight. Never put the whole party on a flight with fewer adjacent seats than the party.
>    - `no_option_found`: no flight passes F-1 to F-4 with seats.
> 2. Every flight in a suggestion passes the departure, status, seat and waiver rules, and seats are shared across bookings.
> 3. Every suggestion with an option goes to the OpenRouter model, in batches. The model may only choose one of the options the code built, and it writes the short reason the agent reads. The code rejects anything else and falls back to the rules' reason, labelled as such.
> 4. Endpoints:
>    - `GET /api/bookings`: newest `cancellation_time` first, with the stored suggestion.
>    - `POST /api/bookings/{id}/confirm`: records the agent's decision in Supabase. It never books.
>    - `POST /api/suggestions/run`: computes and stores suggestions, skipping confirmed bookings and keeping their seats.
>
> **Page (React):** one screen, served by the same FastAPI app.
> - Each waiting row shows `booking_id`, `lead_passenger_name`, `party_size`, origin → destination, `earliest_acceptable_departure`, the suggestion, its status, and a Confirm button.
> - Opening a row shows, on the same screen, each flight's `flight_no`, `departure_datetime`, `open_seats_total` and `open_seats_adjacent_max`, plus `waiver_eligible`, the fare treatment and the model's reason.
> - A split shows who sits together on which flight.
> - A `no_option_found` booking says plainly that no flight met the rules, with no empty panel or endless spinner.
> - After Confirm, the booking leaves the list.
>
> Keys stay in `.env`. Tests first for the split case: BKG-10050 is 3 on WN1028 + 1 on WN1056.

## What changed in Claude Code's output, and why

| Change | Why |
|---|---|
| **Rejected:** the first suggestion for the family of four kept all four on WN1028 with one seated apart (old S-2) | The criteria say "a suggestion that puts all four on the three-seat flight fails". It is now a `split_party_confirm` split (3 + 1), and SPEC.md section 6 and AC-13 were changed to match |
| The model is now asked about every booking with an option, 10 per call, instead of only when there was a real choice | Every suggestion's reason must come from the model, and the free tier allows 50 requests a day, so per-booking calls wouldn't fit |
| The model can't turn a split into a single flight: a split has only one option to choose | Otherwise a "must sit together" note could make the model pick a later flight, and the family-of-four case would no longer be `split_party_confirm` |
| React `style` strings crashed the first page (blank screen) | Replaced them with CSS classes. Found by opening the page, not by the tests |
