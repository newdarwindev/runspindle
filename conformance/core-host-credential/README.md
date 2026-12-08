# Core and Host signed browser-scope conformance (partial)

This fixture tests whether Core's signed binding can commit to a complete
Browser target and whether the exact pinned Host lifecycle adapter rechecks the
same binding. It places a canonical SHA-256 commitment to the full Browser
target in Core's signed `policy_revision`. The Host verifier rechecks that
commitment against current scope and calls Core's `LocalHelper::verify_scoped`
for every Host authorization callback.

The issuer signs the browser target in this fixture. A production issuer must
derive the target from authenticated principal, account, browser, tab, operation,
lease, native-session and frame-origin state; page or task input cannot choose
the digest. A matching hash is not itself authority.

The tests exercise Core-only and Host-only lanes plus their joint path with a
synthetic issuer, a real Core SQLite trust/grant store, a real Host SQLite
lifecycle store, and an independently counted peer. The allowed joint path
launches once. Changes to principal, account, browser, tab, intent, revision,
operation, epoch, either origin, native session or frame deny before a peer
effect. A changed scoped wire also denies. These tests use Core's generic
`Dispatch` authority. A revocation between Host preflight and its pre-effect
recheck also denies the launch. They do not define or grant browser credential
use.

This is a signed-scope binding test, not a production Core/Host credential
adapter and not H03 completion. `BrowserTarget` mirrors the exact Browser pin's
data shape, but the Python Resolver, a credential-specific issuer or capability,
authenticated runtime observation stream, physical browser injection helper
and OpenBao are not invoked here. The issuer is synthetic, and no external
account, provider, secret or live browser is used. Those boundaries remain
required for H03 joint qualification.

Run from the composition root with its Core and Host gitlinks at the commits in
`composition.lock.json`:

```sh
TMPDIR=/srv/builds/cargo/runspindle-161-core-host-credential-20261208 \
CARGO_HOME=/srv/builds/cargo/runspindle-h02-runtime-candidate-20261207/cargo-home \
cargo test --manifest-path conformance/core-host-credential/Cargo.toml --locked
```

Use the PATH Cargo launcher. Its target directory and the temporary SQLite
fixtures belong on the UUID-mounted `/srv/builds` volume.
