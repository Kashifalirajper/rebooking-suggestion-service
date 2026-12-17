# Rebooking Assistant Spec: Denver Storm, November 2026

An assistant that helps contact center agents rebook passengers whose flights were cancelled by the Denver snowstorm. It suggests one rule-compliant option per booking. The agent confirms it with the customer and books it.

## Sources

Every rule below cites one of these:

| Tag | Source |
|---|---|
| **Bulletin x.y** | Storm Travel Waiver Fare Rules Bulletin (Denver, November 2026), clause x.y. Issued 15 Nov 2026 by Southwest Revenue Management |
| **CL-nnn** | Denver storm call logs, CL-001 to CL-060 (15–18 Nov 2026) |
| **INT [hh:mm:ss]** | Agent interview INT-ROSALIND-01, Rosalind Mkhize, Senior Rebooking Agent, 17 Nov 2026. Her minutes are estimates from memory |
| **Readout** | Agent Minutes Readout: Denver Storm Rebooking (computed from the call logs, with the abandoned and blank-timer rows excluded) |

## 1. Goal

Average storm rebooking handle time today is **14.4 min** (Readout, n=58). The target is to halve it, to **under 7 min per itinerary**, without breaking a bulletin rule.

The assistant targets the three heaviest steps (Readout):

| Step | Today | What the assistant removes |
|---|---|---|
| Find Open Flights | 5.4 min avg | Paging through one flight at a time on the seat screen (INT [00:01:09], [00:02:06]) |
| Check Waiver Rules | 3.0 min avg; 4.6 min when `waiver_eligible = false` | Switching to the fare screen for the flag, and re-reading the bulletin (INT [00:05:44], [00:07:05]) |
| Reseat Party | 2.2 min avg; 7.1 min for parties of 3+ | Working out and escalating splits by hand. Split-party calls average 22.4 min, with 8.8 min of hold (CL-004, CL-011, CL-018, CL-032, CL-039, CL-047) |

## 2. Inputs

The assistant uses only the fields that the bulletin names (Bulletin, preamble):

| File | Fields |
|---|---|
| `cancelled_bookings_denver_storm.csv` | `waiver_eligible`, `fare_class`, `fare_paid_usd`, `earliest_acceptable_departure` |
| `flight_seat_availability.csv` | `flight_status`, `departure_datetime`, `fare_class_open` |

The rules also need origin and destination, party size, seat adjacency, the open fare amount and the confirmation number. The bulletin doesn't name fields for these, so they're listed under [Open questions](#11-open-questions) (OQ-1 to OQ-3) and not guessed here.

## 3. Flight selection rules

These apply to every booking, eligible or not (Bulletin 4.3).

| ID | Rule | Source |
|---|---|---|
| F-1 | Only suggest flights departing between 18 Nov 2026 and 23 Nov 2026, inclusive | Bulletin 2.1 |
| F-2 | Only suggest flights with the same origin and destination airports as the original booking | Bulletin 2.2 |
| F-3 | Never suggest a flight whose `flight_status` is `cancelled`. `scheduled` and `delayed` are allowed | Bulletin 2.3 |
| F-4 | Never suggest a flight whose `departure_datetime` is before the booking's `earliest_acceptable_departure`, even if it has open seats | Bulletin 2.4 |
| F-5 | Of the flights that pass F-1 to F-4, suggest the earliest one with enough open seats for the party. Show **one** suggested flight, not a list to page through | Readout (Find Open Flights 5.4 min); INT [00:01:09] |
| F-6 | Flag any `delayed` flight to the agent so they can weigh the weather risk before offering it | Bulletin 2.3; INT [00:12:52] |

## 4. Fare treatment

| ID | Rule | Source |
|---|---|---|
| W-1 | Read `waiver_eligible` from the booking and show it beside the suggested flight. The assistant never re-assesses eligibility; the flag is the decision | Bulletin 1.3, 1.4; INT [00:07:05] |
| W-2 | Loyalty tier never changes fare treatment | Bulletin 4.2 |

### 4.1 Eligible bookings (`waiver_eligible = true`)

| ID | Rule | Source |
|---|---|---|
| E-1 | Show "No fare difference", whether the new fare is higher or lower. Nothing is collected and nothing is refunded | Bulletin 3.1 |
| E-2 | Carry `fare_paid_usd` over unchanged to the new itinerary | Bulletin 3.2 |
| E-3 | `fare_class_open` on the new flight doesn't need to match the original `fare_class`. The customer keeps the benefits of the original fare class | Bulletin 3.3 |
| E-4 | Apply no change fee and no same-day change charge | Bulletin 3.4 |
| E-5 | Show the clause number with the fare result, so the agent can quote it without re-reading the bulletin | Readout (Check Waiver Rules 2.6 min eligible); INT [00:05:44], [00:06:42]; CL-050 |

### 4.2 Bookings not covered (`waiver_eligible = false`)

Section 3 of the bulletin doesn't apply. The original fare class rules do (Bulletin 4.1):

| `fare_class` | Change permitted | Fare difference | Refund of unused value |
|---|---|---|---|
| Wanna Get Away | Yes | Collected if the open fare on the new flight is higher | Per standard fare rules |
| Wanna Get Away Plus | Yes | Collected if the open fare on the new flight is higher | Per standard fare rules |
| Anytime | Yes | Collected if higher | Refundable per standard rules |
| Business Select | Yes | Collected if higher | Refundable per standard rules |

| ID | Rule | Source |
|---|---|---|
| N-1 | Show that a fare difference applies when the open fare on the new flight is higher than the original fare (the amount depends on OQ-2) | Bulletin 4.1 |
| N-2 | The flight must still pass F-1 to F-4 | Bulletin 4.3 |
| N-3 | Never pre-fill the storm waiver documentation line | Bulletin 4.4 |

## 5. Who does what

### 5.1 The assistant suggests on its own

- One usable flight that passes F-1 to F-6.
- The `waiver_eligible` flag and the fare result (E-1 to E-5 or N-1 to N-3), on the same screen as the flight.
- The seating option(s) from the party seating ladder (section 6).
- The documentation line (section 8).
- A handoff and its reason when nothing works (section 7).

### 5.2 The agent must confirm before booking

| ID | The agent confirms | Why | Source |
|---|---|---|---|
| A-1 | The customer accepts the suggested flight. The assistant never books on its own | The customer decides | INT [00:16:36] |
| A-2 | Any party split. The customer agrees, and the agent picks which adult sits apart or travels separately | Families can refuse to split | CL-052; INT [00:12:52], [00:16:36] |
| A-3 | The fare difference on a non-covered booking is quoted and accepted before it's collected | Disputes lead to escalations | CL-013, CL-042; Bulletin 4.1 |
| A-4 | A flagged `delayed` flight is acceptable to the customer | Weather risk is a judgement call | INT [00:12:52]; Bulletin 2.3 |

## 6. Party seating ladder

When a party has more than one passenger, the assistant works down this ladder and suggests exactly one rebooking. The model may only choose between options the code built, or write the reason for the only option. Changed for the agent page handoff criteria (18 Dec 2026): a party is never put on a flight with fewer seats side by side than the people on it.

| Step | Option | Page status | Source |
|---|---|---|---|
| S-1 | **Everyone together on the earliest valid flight.** All seats adjacent. The next valid flight with everyone together is the second option the model may choose | `ready_to_confirm` | Readout (Reseat Party) |
| S-2 | **Split: the largest block together on the earliest valid flight, the rest on the next valid flight.** Used when the earliest flight with enough open seats doesn't have enough side by side (for example 4 open, 3 adjacent). The block sits together on that flight, lead passenger included, and the rest fly on the next valid flight that has seats for them, side by side where a flight allows it. Both flights pass F-1 to F-4 | `split_party_confirm` | Handoff criteria ("A suggestion that puts all four on the three-seat flight fails"); Bulletin 3.5 |
| S-3 | **Everyone together on a later valid flight.** Only when S-2 finds no second flight | `ready_to_confirm` | INT [00:12:52] |
| S-4 | **Split across two flights when no one flight has seats for the whole party.** Each child travels with an adult. Each member keeps the same fare treatment, with no penalty, fee or fare difference because of the split | `split_party_confirm` | Bulletin 3.5; CL-004, CL-018, CL-039 |
| — | Nothing above works | `no_option_found` (H-1) | Section 7 |

**Guardrails**

- G-1: Never suggest a seat or flight that leaves a child without an adult. This depends on OQ-3.
- G-2: Never offer a split when S-1 is available, and never split into more than two groups. Splits are flagged `split_party_confirm` so the agent can check them with the family (split-party calls averaged 22.4 min; Readout; INT [00:15:53]).
- G-3: For S-2 and S-4 splits, link the bookings automatically: write each booking's confirmation number into the other's note, so the party can be found at the gate (INT [00:14:34]).
- G-4: The assistant never books a split by itself (A-2).

## 7. When no flight works

The assistant doesn't suggest a flight in these cases. It shows the handoff and its reason instead.

| ID | Case | Handoff | Source |
|---|---|---|---|
| H-1 | No flight passes F-1 to F-4 | Revenue Management, manual review | Bulletin 2.5, 4.3 |
| H-2 | Customer asks for a different or nearby airport | Revenue Management | Bulletin 2.2, 2.5; CL-012 |
| H-3 | Customer wants travel outside 18–23 Nov | Revenue Management | Bulletin 2.1, 2.5 |
| H-4 | Request made after 23 Nov 2026 | Revenue Management | Bulletin 2.5 |
| H-5 | Customer disputes the fare difference on a non-covered booking, or asks for a refund instead | Supervisor | CL-013, CL-042 |
| H-6 | Party refuses every option, including the split | Supervisor | CL-052 |

## 8. Documentation line

| ID | Rule | Source |
|---|---|---|
| D-1 | On an eligible booking, pre-fill `STORM WAIVER DEN NOV26` followed by the original confirmation number. The agent saves it on confirm | Bulletin 3.6 |
| D-2 | For a split party, pre-fill the same line and the same original confirmation number on **each** rebooked flight | Bulletin 3.6 |
| D-3 | Never pre-fill the line on a non-covered booking | Bulletin 4.4 |
| D-4 | Pre-fill the rest of the note (old flight, new flight, time, waiver used) so the agent doesn't type it by hand | INT [00:03:45]; CL-008, CL-020, CL-037 |

## 9. Acceptance checks

| Check | Given | Expect | Rule |
|---|---|---|---|
| AC-1 | A valid flight departs 17 Nov 2026 | Not suggested | F-1 |
| AC-2 | A valid flight departs 24 Nov 2026 | Not suggested | F-1 |
| AC-3 | A flight to a different arrival airport has seats | Not suggested | F-2 |
| AC-4 | The only flight with seats has `flight_status = cancelled` | No suggestion; handoff H-1 | F-3, H-1 |
| AC-5 | A `delayed` flight is the earliest with seats | Suggested, with a delay flag | F-3, F-6 |
| AC-6 | A flight with open seats departs one minute before `earliest_acceptable_departure` | Not suggested | F-4 |
| AC-7 | Two valid flights have seats | Only the earlier one is suggested | F-5 |
| AC-8 | `waiver_eligible = true` and the new fare is higher | "No fare difference", no fee, `fare_paid_usd` unchanged | E-1, E-2, E-4 |
| AC-9 | `waiver_eligible = true` and the new fare is lower | No refund shown | E-1 |
| AC-10 | `waiver_eligible = false`, Anytime fare, new fare higher | Fare difference shown; agent must confirm before collecting | N-1, A-3 |
| AC-11 | `waiver_eligible = false`, A-List Preferred member | Same treatment as a non-member | W-2 |
| AC-12 | Party of 4; earliest valid flight has 4 adjacent seats | S-1 suggested | S-1 |
| AC-13 | Party of 4; earliest valid flight has 4 open seats, 3 adjacent | 3 together (lead included) on that flight, 1 on the next valid flight; `split_party_confirm`; never all 4 on the 3-adjacent flight | S-2, handoff criteria |
| AC-14 | Party of 4; no valid flight has 4 open seats | S-4 split offered; no fare difference on any member; bookings cross-linked | S-4, G-3 |
| AC-15 | Eligible split party | Documentation line on every rebooked flight | D-2 |
| AC-16 | Non-covered booking | No documentation line | D-3 |
| AC-17 | Customer asks for HOU instead of DAL | Handoff to Revenue Management | H-2 |

## 10. Out of scope

- Re-assessing waiver eligibility (Bulletin 1.4).
- Alternate airports, travel outside the window, and requests after 23 Nov. These go to Revenue Management (Bulletin 2.5).
- Fare exceptions, refunds and disputes. These go to a supervisor (CL-013, CL-042).
- Moving other passengers' seats or holding seats (INT [00:13:43]).
- Booking without the agent's confirmation.
- Hotel vouchers and other promises to the customer (INT [00:03:45]).

## 11. Open questions

| ID | Question | Why it matters |
|---|---|---|
| OQ-1 | Which fields hold origin and destination, party size, the original confirmation number, and open seat count with adjacency? The bulletin names none of them | F-2, F-5, section 6 and D-1 can't be built without them |
| OQ-2 | Where does the open fare amount on the new flight come from? `fare_class_open` gives the class, not the price | N-1 needs an amount to quote |
| OQ-3 | Is there a field showing which party members are children? | G-1 and S-2 depend on it. Until it exists, the agent asks (A-2) |
| OQ-4 | Bulletin 2.1 allows departures only from 18 Nov, but cancellations began 15 Nov, and some logs suggest same-day rebooking on 15–17 Nov (CL-001, CL-031). Should departures on 15–17 Nov be allowed? | F-1 would block those flights |
| OQ-5 | Does an S-4 split still need floor lead approval? Bulletin 3.5 allows splits, but today agents message a lead (INT [00:13:43]) | Lead approval would keep the queue problem the assistant is meant to remove |
| OQ-6 | Is "weather risk" anything beyond `flight_status = delayed`? | F-6 only knows the status |
| OQ-7 | Which time zone does `departure_datetime` use, and is the 18–23 Nov window in local time? | Flights near midnight could fall on the wrong side of F-1 |
