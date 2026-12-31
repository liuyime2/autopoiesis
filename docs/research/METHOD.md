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
| 5. Chance | Does it beat ideas drawn from a hat? | As many formulas, as long, put together by chance from the same names and operations get the same screen, the same learner and the same look. A batch is kept only if it is ahead by two standard errors | `proposer_t` |
| 6. Account | Does it reach an account that may only buy 60 names? | The real trading program against a simulated broker, 26 weeks, name by name | `same_holdings`, `result_gap_pct`, `reaches_account_pct` |
| 7. Proof | Does it hold on data nobody has used? | One registered system, one look at kept companies, one exam | `rounds.open_years` refuses both; the full test |
| 8. Money | How much, and when do we stop? | The account holder decides. The stop is registered before the full test | Not built yet |
| 9. Lesson | What do we try next? | Every idea's fate and its reason go into the next proposal | the `ideas` of each line in `rounds.jsonl` |

`make rounds` runs steps 1 to 6 and 9 by itself. It first uses up the listed [changes](changes.json), then explores. It stops and asks for help after three
rounds without progress. Steps 7 and 8 never start by themselves.

## What an idea may be

The learner already holds every basic signal and any sum of them. What it cannot see alone is what no sum says: a **condition** (a signal that matters more, or
turns round, where another is high), a ratio of accounts, one change against another. Large studies find most of the gain of machine learning there
([Gu, Kelly, Xiu](https://nber.org/papers/w25398)). An idea is therefore a **formula** that a language model writes, up to 12 lines:

    drop = -sum(ret, 63)
    score = where(cash_flow / assets > 0, rank(drop), 0)

(the form only.) `formula.py` holds the language: daily prices and dollars of the last 252 days, 26 accounts and the same a year before, what a company is worth,
insiders, words of reports, and about 25 operations. **What the model writes is never run.** Our program reads it, refuses all that is not in the language, and works it out
itself, on data that ends the day before. Before the screen every formula is worked out a second time with the future deleted; one difference stops the loop, because
then our program is wrong.

**Correction, 2026-12-31:** shares of planted effects "found" were measured in worlds with half the real noise and are too high ([the rounds](../evidence/rounds/README.md), "The synthetic worlds were too quiet").

That it matters was measured on SYNTHETIC effects of 4% a year (96 worlds, `docs/evidence/rounds/hidden_formulas.py`, 2026-12-30, 1,500 companies, 20 bps):

| Effects sit on | Formulas on the table | Found | Earns a year |
|---|---|---|---|
| 6 formulas drawn by chance | those six | 95% | +2.1% |
| 6 formulas | none | 24% | +0.4% |
| 6 formulas | six wrong ones | 32% | +0.6% |
| 6 basic signals | none | 95% | +3.0% |
| 6 basic signals | six useless ones | 95% | +3.0% |
| nothing | six useless ones | 0% | -1.1% |

A useless formula costs little and a missing one costs most of what there is, which is why the search is wide and the screen mild. The 24% come from formulas that are partly
like basic signals. This shows that the loop would hold a right formula. It does not show that a model can write one: that is step 5.

**Who writes.** `qwen3-coder:30b` on this machine. It was published before the exam's years begin, so it cannot know them. Fixed before it was asked: of 12 formulas at least 6 must pass
the screen. 7 did (11 were in the language). Whoever maintains this code writes no formula, because a later model may know the exam's years.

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
- An earlier test found one small model's proposals no better than chance (C8). This one gives a larger model a language, more accounts and the fate of earlier formulas. It may fail again; after three batches in a row that do not beat chance the loop stops and says so.
- **It did fail (2026-12-31):** three batches, 1.5, -0.3 and 1.2 standard errors ahead of chance, and the loop stopped ([rounds](../evidence/rounds/README.md)).
- Some accounts read 0 where a company only names them in its own way (goodwill of JPMorgan). A fact used by the model is as good as the filing's tags.
- Ideas about new kinds of data (news, holdings of other managers) need a person to add the field first.
