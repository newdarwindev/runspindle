# Invoice correction qualification (Root #130)

Run from the Root composition with the exact pinned Refinery checkout:

`python3 -B -m unittest discover -s tests -p 'test_invoice_correction.py' -v`

This is the Current contract for a future Next parity check, not another
trainer. The fixture locks one fictional correction and two never-trained-on
held-out inputs: an exact match and a refusal on ambiguity. The actual pinned
Refinery lineage builder, durable evaluator, local serving registry and loader
run offline. The independent reader checks the persisted held-out identities,
per-attempt expected decision digests, simulated token, price and time counts,
and concrete route load effects. Approval is separate from evaluation; a
mismatched approval is refused. A scripted post-activation stop triggers the
actual pinned rollback to the exact incumbent.

Both arms pass the two held-out cases in the positive fixture: the fixed
baseline consumes 12 tokens, 24 fictional units and 20 scripted ticks; the
fixed candidate consumes 6, 12 and 10. The one scripted preparation call is
separate. A cheaper candidate which matches an ambiguous invoice fails, and
withdrawn, unapproved and split-contaminated correction fixtures dispatch no
training. Forged status and cost evidence are negative controls, not results.

This run uses standalone synthetic invoice consent and a scripted provider;
real training, live approval, real money, real human time and the signed
invoice-specific materialization seam are not run. The existing signed
materialization contract is covered separately by H10 (Root #17/#18, Refinery
#16); an H10 pass does not turn this invoice fixture into a signed invoice run.

The companion signed boundary can be replayed with
`python3 -B -m tools.materialized_feedback_hero` on the exact Tether and
Refinery pins. It checks signature rejection, withdrawal, source revocation,
wrong-purpose/missing-consent refusal and recovery after interrupted commit.

A separate probe now exercises the actual invoice-specific signed handoff and records the materialization refusal against the Current pins. [Signed invoice correction evidence](invoice-signed-correction.md)
