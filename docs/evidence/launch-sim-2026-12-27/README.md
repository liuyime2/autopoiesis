# Launch simulation, 2026-12-27

**Simulated data.** The daemon, loop, Guardian, executor, reconcilers and journal are the real code. The
broker, its answers, the clock, the model and all price moves on "Monday" are not. Real inputs, read once
on 2026-12-27: the starting account, last prices, asset list, calendar and daily bars, which are not kept
here. Every network call raises, so nothing was sent.

**Question.** On 2026-12-28 the agent sells 48 stocks and buys VTI and ITOT. What happens if that day is
not calm? Rules written before the final run: no limit broken, cash never negative, and the switch
finished before the simulated Thursday, except where the targets file is missing or edited, the broker
refuses one stock for good, or orders never fill completely.

| | Release `764c8d1` | Fixed code |
|---|---|---|
| Scenarios finished | 58 | 66 |
| A limit broken or cash below zero | 4 (cash down to -$5,171, holdings up to $108,619 of $105,000) | 0 |
| Stuck: later orders blocked, or a fund never bought | 12 | 0 |
| Later than the rule allows | not counted | **1** |

**One scenario misses the rule.** With 10% of orders timing out at random, ITOT was bought on Thursday at
09:35, a day late. Each timeout stops new orders until the broker's records settle it, and the basket is
looked at only in the first rounds of a day. No limit was broken.

A calm day gives 52 orders, VTI $14,955, ITOT $15,025, T-bill ETFs $39,687 and cash never under $5,071.
On 9 of 13 chosen real days, most of them crashes, the $500 daily-loss limit refuses the funds on Monday
and they are bought on Tuesday. That is the limit working, and it means a day in cash.

**What was wrong and is fixed.** One refused or lost order blocked every later order and then the next
start. T-bill ETFs filled the room of a fund that missed its day. A buy not yet filled was not counted.
The daily order count was never started again.

**What this does not show.** The broker is written from Alpaca's published behaviour, and the real one can
differ. The scenarios are the ones somebody thought of. Nothing here says that the strategy earns money.

`results.txt` has every scenario. `scen.py` defines them, `world.py` holds the broker with its own checks
of each limit, and `run.sh` runs one: it needs a deployment's settings and a file written by `capture.py`.
