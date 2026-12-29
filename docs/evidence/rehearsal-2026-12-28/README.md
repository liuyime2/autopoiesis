# The rehearsal of 2026-12-28 and 29

The real daemon against a SIMULATED broker and clock. The account, the prices and the journal are the real ones of 2026-12-28.
`rehearsal.txt` is the whole output of the run that passed; its line is in [`rehearsals.jsonl`](../rehearsals.jsonl).

**Result: 64 of 64 scenarios pass** on code `01b965790bdef732`. Replaying the session of 2026-12-28 gave 52 orders against 52 real ones,
and cash at the close of $5,040 against $5,097. One order went at another time: the SGOV purchase, 09:35 in the rehearsal and 10:26 for real.

## What it found before any of it was installed

| Defect | Effect |
|---|---|
| Cash was read before the resting orders | an order filled in between was counted twice |
| A refused fund order was not tried again until the next day | the money stayed idle for a day |
| The documented way to roll back was refused by the tool | no way back in an emergency |
| One failed read of the exchange clock was taken for a closed market | the daemon slept 11 minutes; with 5% of reads failing, 16 minutes without a round |

## Would it have caught the old defects?

Twelve defects that once reached the live account were put back, each on its own. **10 of 12 were caught.** The code without
them passed the same scenarios with no false alarm.

| Commit that fixed it | What the rehearsal showed |
|---|---|
| `d0464c5` Give v7 target selection the membership history its residual factors need | a part of the rehearsal failed |
| `21a4d4c` Install the readiness timers on every deploy and fail the gate on a unit pinned to another release | a part failed |
| `d376a18` Keep an ETF's Yahoo valuation when only its earnings calendar 404s | a part failed |
| `68d5c21` Read the scored rows once per screen pass, so maintenance stops halting trading | no round for 86 minutes |
| `bfd2a71` Re-parse only the journal generation that changed | no round for 32 minutes, no sign of life for 39 |
| `4d4ee2c` Group the evaluator's evidence once, so doctor finishes and the gate can read it | no round for 53 minutes, `doctor` took 231 s |
| `986f267` Hold the journal lock for the read only, so readiness cannot stall the daemon's append | no round for 36 minutes, the journal locked for 54 s |
| `298a096` Measure quote freshness against the quote, and keep the price's age visible | ITOT was not bought |
| `4db3838` Keep one refused, lost or slow order from stopping every later trade | many scenarios failed |
| `8f1ad7a` Refuse an order whose session has closed between the snapshot and the submit | an order sent after the close |
| `e8d3262` Stop counting today's trades by reading the whole journal | **not caught**: 11 to 13 minutes without a round, under the limit of 15 |
| `0eb0630` Give doctor one point-in-time journal so it fits inside the wrapper's 180 s | **not caught reliably**: `doctor` took 146 s and 197 s in two runs, limit 180 s |

The two that were not caught made the daemon slower without breaking a limit.

## What it cannot show

- What a broker does that nobody has seen yet. A new kind of answer has to be met once before it can be simulated.
- How fast this machine will be. The slow runs stretch measured times by 5 and 10; other work on the host can be worse.
- Whether the portfolio earns money.
