"""Synthetic worlds as noisy as the real thing. Importing this puts them in place of the quiet ones for the scripts of this folder.

A world of `own_alpha.Table.steps` gives every company another's scores. Its errors are about half the real ones (`world_error.py`), so the share of
planted effects found in it is too high. Here everybody keeps their own scores and positions. From the daily returns of the signals, all at once, the mean of each is
taken out, so that nothing works, and blocks of 21 sessions are drawn again by chance. What signals share, and how they move together, stays. SYNTHETIC; the means are not shown.
"""

import dataclasses

import numpy as np

import own_alpha as learner

BLOCK = 21
_real = learner.Table.steps
_kept: dict[int, list] = {}


def steps(self: learner.Table, seed: int | None = None) -> list:
    if id(self) not in _kept:
        _kept[id(self)] = _real(self)
    real = _kept[id(self)]
    if seed is None:
        return real
    r = np.concatenate([s.returns for s in real])
    r = r - r.mean(axis=0)
    begins = np.random.default_rng((21, self.start, len(r), seed)).integers(0, len(r) - BLOCK, len(r) // BLOCK + 1)
    r = r[np.concatenate([np.arange(b, b + BLOCK) for b in begins])[:len(r)]]
    first = real[0].t
    return [dataclasses.replace(s, returns=r[s.t - first:s.stop - first]) for s in real]


learner.Table.steps = steps
