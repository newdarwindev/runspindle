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
