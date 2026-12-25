# C8: does the model propose better signals than chance? Fixed 2026-12-25 before any proposal was scored

- Model arm: the deployed model (gemma4:e4b, thinking off, temperature 0.8) sees the field list, their
  meanings and the grammar, and proposes signals until ten distinct valid ones exist. It is told no result.
- Random arm: ten signals drawn uniformly from the same grammar, each with the same number of terms and the
  same way of combining them as the model's signal of the same rank.
- Both arms are registered and judged on DEV by `tools/signal_breadth.py` at 5%/10 one-sided. Those that pass
  may open the confirmation window once.
- Comparison: the mean t of the model's ten against the mean t of 2,000 groups of ten drawn from 300 more
  random signals of the same shapes. "The model adds value to the search" is supported iff the one-sided p
  is below 0.05. The 300 are a yardstick; none can be promoted, whatever it scores.

Limits stated first. The model was trained on papers about these very effects, and DEV (2021-08..2025-10) may lie
partly inside its training data, so a win on DEV is not foresight. Only the confirmation is a fair test, and it
too lies in the past the model has read about. A loss is informative: it had every advantage. The signals draw on
overlapping data, so their t-values are correlated and the comparison is approximate.
