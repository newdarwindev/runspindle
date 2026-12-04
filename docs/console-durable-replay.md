# Console #9 disconnected replay

From the root composition checkout, run the following command with local Git
repositories containing the two commits in `scenarios/console-replay-pins.json`.
It requires Node 20 or later and Python with Ed25519 support from
`cryptography`. The recorded run used Python 3.15.2, cryptography 50.0.2 and
Node 26.13.0.

```sh
python3 tools/verify_console_replay.py --tether ../replay-tether --console ../replay-console
```

Set `TMPDIR` to the designated data volume when applicable. The disposable
component clones copy Git objects, so the source and temporary directory can
be on different filesystems.

The command checks out both component commits in a temporary directory. The
Console regression suites use loopback for revocation. The replay uses local
pipes, SQLite, a synthetic Slack identity and one ephemeral Ed25519 key across
writer and reader restarts. Standard output is a JSON receipt.

| Projection field | Composition mapping |
| --- | --- |
| Source and signing identity | The composition fixture selects the source, pinned task and trusted Ed25519 public key. The fixture key is generated per run and discarded with both stores. |
| Task, host, workspace and epoch | The #43 consumer checks the entire admission binding against the fixture grant for the expected revision, including operation and policy. |
| Native session and browser | Copied from the trusted descriptor. |
| Revision and label | The admitted revision and the normalized event digest from the validated admission request. Raw Slack text is excluded. |
| Observation time | The synthetic producer clock sample supplied for that admission, in milliseconds. Console reads a distinct clock on reconnect. |
| Connection and authority | Online describes this fixture source. The projection is simulated, carries synthetic component evidence and denies control. |

The SQLite observer reads and hashes the exact serialized payload bytes.
Console verifies the signed head separately, then reports its authenticated
inclusive range. The harness compares both with independently constructed
expected records. For the missing-middle copy, a subsequent healthy connection
on the same Console instance proves the rejected replay preserved checkpoint 1.
The command also replays that case after disabling only the two contiguity guards
in the disposable Console checkout and requires failure at the acceptance
assertion.

For closure, fetch current histories into the local repositories, select the
reviewed landed pins and run the same command with `--require-landed`. That
option checks all three commits against the current canonical GitHub main refs
and verifies the root fixture and harness bytes against their commit. The
development pins qualify disconnected replay with the synthetic identity.
Mapping review, landed verification and issue closure are separate steps.
