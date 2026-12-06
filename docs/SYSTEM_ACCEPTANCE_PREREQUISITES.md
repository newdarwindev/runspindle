# Joint system acceptance prerequisites

[Issue #163](https://github.com/newdarwindev/runspindle/issues/163) requires a
joint run with actual pinned adapters. Run
`python3 tools/acceptance_gate.py system-test` to obtain a machine-readable
preflight from a normal checkout, even without initialized components. The
command deliberately returns 78. It verifies the tracked composition gitlinks
against `composition.lock.json`, lists all twelve lane issues, and hashes the
included reference files. A reference hash identifies bytes, not a passing
qualification receipt.

The existing H02/H07 driver uses real pinned components inside its limited
boundary and a scripted native peer or destination transport outside it. Other
references describe component cases, partial integrations, or offline
rehearsals. This preflight executes none of them and does not change the
existing workflow, admission, credentials, or network policy. Keep the
ordinary scoped checks separately runnable.

A future driver must use a compatible set of actual isolated adapters, bind
fixture/dependency/source and receipt digests, and demonstrate the joint
identity/fault/teardown conditions in issue #163. Until then neither an
individual component pass nor this inventory may turn the system gate green.


## Opt-in H10 bounded observation

With the two clean source checkouts prepared as in [the H10 guide](FEEDBACK_HERO.md),
rerun the existing materialized-feedback lane and bind its fresh receipt to this
matrix and the current pinned inputs:

```sh
python3 -B tools/system_acceptance_preflight.py \
  --tether /prepared/tether --refinery /prepared/refinery
```

The command still exits 78. A verified bounded result appears separately under
`bounded_observations`; all twelve joint phase outcomes remain `not_run`. It
records source, scenario, and result hashes alongside the exact composition
pins. Tether and Refinery execute actual local component code and SQLite with
independent inspection across restarts, but transport, identity authority, and
grants are synthetic. This is neither full H10 nor cross-lane acceptance.
The command does not fetch inputs, dispatch CI, or contact providers.


Add `--family-case heldout` to run the separately pinned synthetic family mapped
to evaluation instead of optimization. It verifies exact batch bytes and
independently recomputes the family partition from the SQLite observations;
wrong-purpose and withdrawn reads must still yield no bytes. Both family
fixtures use two clean repetitions and verify removal of their temporary
workspace after the workers exit. The default train fixture is unchanged.
These are separate single-family observations, not proof of mixed-family
isolation, a live source, or full H10.
