# H11 serving recovery lane

`tools.serving_hero.py` runs the H11 Refinery-only recovery scenario against the
exact Refinery commit in `composition.lock.json`. It uses a scripted provider,
a synthetic approval verifier and a disposable SQLite serving target. Two
repeated runs qualify paired held-out evaluation under one eight-attempt global
budget, independent serving-byte readback, fresh-process recovery after the
candidate load, and rollback to the exact approved predecessor.

Negative cases reject forged approval, an approval bound to a changed candidate
digest, and stale-generation rollback before any additional load. A deliberately
false loader acknowledgement is detected by independent readback. The scenario
does not test the Core approval lane: the pinned Core reports native activation
as not implemented. Production authority, DSPy execution, provider trials and
full-system acceptance remain blocked or not run; issue #157 remains open.

Run the lane and test from the repository root:

```sh
python3 -B -m tools.serving_hero
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q tests/test_serving_hero.py
(cd components/refinery && PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -q tests/test_durable.py tests/test_qualification_thresholds.py tests/test_sample_policy.py)
```

Exact source and outcome hashes are in [the H11 evidence record](H11-serving-hero-evidence.json).

The [2026-12-08 replay](H11-serving-hero-run-20261208.json) again passed the
two-repeat Refinery-only recovery lane on Python 3.14.8, detected the false
loader acknowledgement, and passed both focused tests. Core approval remains
not implemented at the pinned Core revision, so joint and full-system
acceptance stay blocked.
