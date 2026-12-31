# How this system looks for alpha

Leading managers keep their signals secret but not how they search ([review, section 16](SYSTEM_REVIEW_2026-12-24.md)). This is that way of working, cut to
one account, and where the code holds us to it. A rule that nothing enforces is marked so.

**The idea in one sentence.** Ideas are cheap and mostly wrong, so make many, drop them early for reasons that have nothing to do with their returns, let
the past weigh the rest together, and spend the few honest looks at real returns on the whole.

## The cycle

| Step | The question | How it is decided | Held to by |
|---|---|---|---|
| 0. Data | Would we have known it, and is it the same company? | Failed companies are in, and gone at the rate they went. Adjusted moves agree with raw ones. Every ticker belongs to its holder of that day, and no price row goes on after a long hole | by hand, [`rounds`](../evidence/rounds/README.md), round 16; it was skipped once and the first look had to be thrown away |
| 1. Reason | Who is on the other side of the trade, and why do they not stop? | One sentence before anything is measured. No reason, no idea | `explore.answers` drops an idea without one. If the reason is good is not checked |
| 2. Screen | Is it new, and known for enough companies? | At most 0.7 alike to any signal there is; known for half the companies | `explore.screen`, which reads no return and may be used without limit |
| 3. Sight | Would we see it if it were there? | Effects of a known size are planted in real data. 80% must be found, and 5% at most when nothing is there | `found`, `false_passes` in [`goals.json`](goals.json) |
| 4. Weight | How much of it do we hold? | The past alone, month by month, all signals together, after cost. Nobody picks | `own_alpha.believer` |
| 5. Chance | Does it beat ideas drawn from a hat? | As many ideas drawn by chance get the same screen, the same learner and the same look | `proposer_t` |
| 6. Account | Does it reach an account that may only buy 60 names? | The real trading program against a simulated broker, 26 weeks, name by name | `same_holdings`, `result_gap_pct`, `reaches_account_pct` |
| 7. Proof | Does it hold on data nobody has used? | One registered system, one look at kept companies, one exam | `rounds.open_years` refuses both; the full test |
| 8. Money | How much, and when do we stop? | The account holder decides. The stop is registered before the full test | Not built yet |
| 9. Lesson | What do we try next? | Every idea's fate and its reason go into the next proposal | the `ideas` of each line in `rounds.jsonl` |

`make rounds` runs steps 1 to 6 and 9 by itself. It first uses up the listed [changes](changes.json), then explores. It stops and asks for help after three
rounds without progress. Steps 7 and 8 never start by themselves.

## What an idea may be

The learner already holds every basic signal and any sum of them. What it cannot see alone is a **condition**: a signal that matters more, or turns round,
where another is high. Large studies find most of the gain of machine learning there ([Gu, Kelly, Xiu](https://nber.org/papers/w25398)). An idea is
therefore a pair of fields and windows from a fixed menu. A model may name them; it cannot write code.

That it matters was measured on SYNTHETIC effects of 4% a year (96 worlds, `docs/evidence/rounds/hidden_conditions.py`):

| Effects sit on | Ideas on the table | Found | Earns a year |
|---|---|---|---|
| conditions | the right six | 57% | +2.1% |
| conditions | none | 1% | -0.5% |
| conditions | six wrong ones | 1% | -0.3% |
| basic signals | none | 86% | +3.3% |
| basic signals | six useless ones | 83% | +3.2% |

A useless idea costs little and a missing one costs everything, which is why the search is wide and the screen mild.

## Which numbers may be looked at

| Data | How often | What it can show |
|---|---|---|
| Planted effects, coverage, likeness, cost, size of the error | without limit | that the method works |
| Design years, 2018-01 to 2025-10 | 20 looks, each written down first; one was spent before the first round | which version to go on with, never proof |
| Companies 501 to 1,200, 2018-01 to 2021-07 | once | proof |
| 2025-11 to 2026-12-28 | once, after the account holder's yes | an exam |

## When something fails

1. **Not found when planted:** the instrument is too weak. Lower the error or widen the companies. More ideas will not help.
2. **Found, but no better than chance:** the reasons are poor. Change who proposes, or what they are told, not the threshold.
3. **Good in research, poor in the account:** cost, 60 names or a program error. Compare the two name by name.
4. **Good in one half only:** treat it as luck.
5. **A change sent back that made most things better:** find what stopped it before dropping it. In round 3 it was a rule of the live account the calculation left out.
6. **Never** lower a bar, reopen a look or drop a failed test from the count.

## Limits

- A language model, and whoever wrote the list of changes, has read about these years. Good ideas on the design years are partly memory. The exam is free of it only for a writer whose training ended before 2025-11; the model that wrote the list of changes knows of the world until 2026-10. What decides then is data from after the system is registered: the paper account.
- Keeping what did best in a few looks favours luck. The count of looks is reported with every result.
- An earlier test found one small model's proposals no better than chance (C8). This one gives a larger model reasons, a wider menu and the fate of earlier ideas. It may fail again.
- Ideas about new kinds of data (news, holdings of other managers) need a person to add the field first.
