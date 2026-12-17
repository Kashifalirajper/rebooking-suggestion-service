# Open questions

These are things the service needs but the data or spec doesn't settle. Each one says what the code does today.

| # | Question | What the code does now |
|---|---|---|
| 1 | Which members of a party are children? The data has `travels_with_infant` and free-text notes ("Two children in party of 4"), but no ages (spec OQ-3) | It never splits a party across more than two flights, and A-2 asks the agent to make sure every child flies and sits with an adult (G-1) |
| 2 | Where does the "original confirmation number" for the documentation line come from? (spec OQ-1) | It uses `booking_id`: `STORM WAIVER DEN NOV26 BKG-10023` |
| 3 | The data gives only the largest adjacent block per flight, not a seat map | It assumes the block shrinks to the seats left once some are assigned. It never invents seat numbers; the agent picks the actual seats |
| 4 | Is `fare_paid_usd` the whole party's fare and `base_fare_usd` per seat? | For non-covered bookings it only flags that a fare difference may apply (N-1) and leaves the quote to the agent (A-3). No amount is calculated |
| 5 | The flight file ends mid-row at WN1154 and has no flights for 22–23 Nov, although the waiver window runs to 23 Nov | 6 bookings get a Revenue Management handoff (H-1). A complete file may give them flights |
| 6 | Which time zone are the times in? (spec OQ-7) | Times are compared as written, with no time zone |
| 7 | Should bookings be served by queue order or by earliest departure? | A batch run goes in `earliest_acceptable_departure` order, then `booking_id` |
| 8 | Should a couple or a small party whose flight has seats but none side by side really split across flights, rather than sit apart on one flight? The criteria rule out "all four on the three-seat flight", so the code applies the same rule to every party size | 51 bookings are `split_party_confirm`. Each needs the family's agreement (A-2) |
| 9 | When a party splits, which members of the second group must travel with an adult? | The page shows the lead passenger in the first group and asks the agent to check (A-2, G-1) |
