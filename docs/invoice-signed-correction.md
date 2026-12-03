# Signed invoice correction at the Current dataset boundary

Tether authenticated the synthetic operator's signed correction to the retained invoice 106 suggestion. The original artifact says `wrong:108` and the signed reply says `match:106`. Refinery committed the corrected gold to the training family after the fixture granted exact collection and training use. The following call to `DatasetRegistry.materialize` stopped with `attributable thumbs-up required`. A fresh read-only observer found zero dataset items, optimizer attempts, experiments and activations. Dataset materialization for changed-answer corrections remains **blocked** at these component pins.

| Case | Observed result |
| --- | --- |
| Wrong HMAC signature | Tether rejected the call. Its feedback revision count remained zero before the valid signed reply. |
| Exact consent and correct signed label | One immutable correction and one train-family lineage. Its stored gold, actor, source input, original artifact digest and locked family matched the signed fixture. Projection refused the correction. |
| Missing training permission | The signed correction remained attributable. The lineage store, dataset, experiment and activation tables remained empty. |
| Wrong label signed by the permitted actor | The independent reader rejected the signed label after reading the durable state. The run returned failure under normal and optimized Python. |

The current projection recognizes attributable thumbs-up events. Dataset preparation also checks that the selected gold equals the target output bytes. To support this fixture in the materialized path, the component must preserve both the original target and the authorized corrected bytes with their separate digests, retain the family partition, and recheck current use permission and withdrawal. Until that path is qualified, the fixed candidates in the economics comparison have standalone synthetic lineage. The comparison supplies no observation of a candidate trained on this signed correction. [Current scripted comparison](invoice-correction-offline.md)

## Reproduce

With the composition-pinned Tether and Refinery source checkouts initialized, run the following from the repository root. The component workflow also prepares exact sources through its two existing feedback source variables. The experiment uses a fresh temporary directory, synthetic identities and signing key, a deterministic clock, a fake message destination and actual component SQLite stores. A bounded worker starts with an isolated Python path and a minimal environment. It denies network and process calls except the pinned Tether dependency's read-only Git identity check. The parent reads the retained records after the worker exits and removes the temporary stores.

```sh
python3.13 -B -m unittest discover -s tests -p 'test_invoice_signed_correction.py' -v
python3.13 -B -O -m unittest discover -s tests -p 'test_invoice_signed_correction.py' -v
python3.13 -B -m tools.invoice_signed_correction
```

The successful probe invocation reports the observed blocked status. Tether was pinned at `1e8d2091c55dfad47fdc64ec2e73fcd946da9921` and Refinery at `d86a720b0a41bbc8e2dfefb773348aaaa563961b`. The signed event SHA-256 was `d50e0e50a9aeb70ac3e5684fca6208bb8499fcc1ca3db17607813a0a5ddbe524` and the accepted lineage SHA-256 was `0d40f3c89dc1005865d591b07866f94923bf612a5ac74599fceeb34f374a2fe1`. Both Python modes emitted the same probe output. The original H10 thumbs-up scenario was also rerun in both modes. Its complete normalized result matched the previously retained receipt.

## Replay against the reviewed Refinery candidate

This companion exercises the same signed invoice-106 event on Refinery candidate `52c733ea4062d5e6ebe63a740ea2cb3f3c1ad526`. It combines the signed correction with genuine synthetic thumbs-up events for the frozen ordinary and ambiguous invoice cases. Their signed provenance gives the three-record cohort its own locked split digest, `92dc25dea66f539cab84dc867f0d3fcd6b5f9ed1090a26b24b80a62211556e27`.

From this Root checkout, set `tether` to a Tether checkout at `1e8d2091c55dfad47fdc64ec2e73fcd946da9921` and `refinery` to a local Refinery Git repository containing the candidate commit. The parent reads the declared files directly from that commit. Each invocation creates fresh stores, runs an isolated worker with a 90-second timeout, checks for a forbidden external operation and verifies teardown.

```sh
tether=/path/to/pinned-tether
refinery=/path/to/refinery
for scenario in owner good degraded withdraw denied; do
  python3.13 -I -B tools/signed_invoice_durable_trial.py "$tether" "$refinery" "$scenario"
done > normal.jsonl
for scenario in owner good degraded withdraw denied; do
  python3.13 -I -B -O tools/signed_invoice_durable_trial.py "$tether" "$refinery" "$scenario"
done > optimized.jsonl
cmp normal.jsonl optimized.jsonl && shasum -a 256 normal.jsonl
```

The five receipts matched byte for byte in normal and optimized Python, with combined SHA-256 `45d20484f11258d4b3e280ce394546225aa3192d3e062132bc89da8df1f05e52`. The staged component archive SHA-256 was `54ab691c27a179ad52cdeefef1eff50b3ada3675509a4461f08e70270175609c`.

| Scenario | Artifact and observation |
| --- | --- |
| `owner` | A durable Session used reviewed materialized items for one training attempt and four held-out attempts. Its fixture checkpoint was `9f28c6b08767b2b34051e7e6d86f1d9f11ded7cf254a965e9143955817533cb0`. Both arms scored 2/2, and a new Session recovered the result with zero additional calls. DSPy compilation was not run. |
| `good` and `degraded` | The fixed-program evaluator used baseline `22686147fe383921f2d8e55e26be3c78582691e98284fb677e07118cd476b3b7` and challenger `805fa9a3fba33c6d91bcaafdb66d4c0f2ad508a822afc8d7a7001b22cb659fae`. Both met the locked floor in `good`. The injected ambiguous false match blocked the cheaper challenger in `degraded`. Each comparison settled five attempts. The held-out arms used 12 vs 6 scripted tokens, 24 vs 12 fictional units and 20 vs 10 synthetic ticks. |
| `withdraw` and `denied` | Withdrawal of the corrected item or denial of its current use excluded the run before the first training attempt. |

The original five cases each started and ended with an empty serving route. This replay measures neither actual provider spend nor human-active time and makes no real savings claim. Separate synthetic approval, installation and rollback evidence remains in the [original fixed-program comparison](invoice-correction-offline.md).

### Approved installation and rollback on the signed cohort

Run the same companion command with `release` in a fresh disposable fixture. This case uses the same signed split, current materialized grants and two fixed program digests as `good`. Four settled calls qualify the incumbent before its first installation. The five comparison calls run while that incumbent is active. Each installation requires a separate synthetic grant bound to the exact program, evaluation, policy and local environment.

| Independently observed point | Active generation | Loader calls | Served program |
| --- | ---: | ---: | --- |
| Before admission | 0 | 0 | Empty |
| Incumbent installation and completed challenger comparison | 1 | 1 | Incumbent |
| Absent grant, forged proof, wrong artifact digest, and stale generation, checked individually | 1 | 1 | Incumbent |
| Approved challenger installation | 2 | 2 | Challenger |
| Injected unsupported post-install request failed | 2 | 2 | Challenger |
| Rollback completed | 3 | 3 | Original incumbent |

Read-only SQLite observers verify the loaded bytes, complete loader call log, registry generations, pending state, immediate predecessor and original approval digest at each point. The injected request drives the accepted candidate's real local prediction method into its unsupported-input error. A successful `hello` request confirms the expected program after installation and again after rollback. All routes and grants exist only inside the disposable test. This case adds a separate receipt to the original five.

## Replay with the updated Refinery review

The original invocation uses the historical candidate above. To repeat the
six scenarios with the updated Refinery #127 candidate, append
`--refinery-revision dbb5190f587e9cad67f2c6a7748586d262624bb8` to each
invocation. The runner checks the staged archive against the digest recorded
for the selected revision before extracting code or starting the worker.

The updated source archive had SHA-256
`7f7359ad270db94340a8cf5dafd9e2bb577965f524acacdf78b12a969f30812a`.
All six normalized receipts reproduced the historical results, including
zero training attempts for withdrawn or denied examples and restoration of
the original serving digest at generation three. Only the candidate revision
and source archive digest changed. Units and ticks in these fixtures are
scripted. Actual spend and human-active time remain unmeasured.

Both new CLI runs completed five cases while other suites ran concurrently.
Their release workers reached the 90-second deadline. Serial reruns of that
case completed in both Python modes and reproduced the expected receipt.

## Offline Bootstrap comparison

Run this qualification in the isolated ARM64 guest with its reviewed Python
3.14.0 OCI image, the byte-verified DSPy 3.1.0 dependency directory, and the
pinned Git executable. Supply a standalone checkout of Tether at
`1e8d2091c55dfad47fdc64ec2e73fcd946da9921`. The worktree and its Git metadata
must both be readable inside the container. The composition checkout, Tether,
dependencies and archive are mounted read-only.

```sh
git -C "$REFINERY" archive --format=tar cd65e560950b1ba47be29d8bc0eec3a5cbb1a356 > "$PWD/refinery.tar"
for mode in good degraded withdraw denied; do
  for optimize in '' '-O'; do
    docker run --rm --pull never --platform linux/arm64 --network none \
      --read-only --cap-drop ALL --security-opt no-new-privileges \
      --memory 1536m --cpus 2 --pids-limit 256 --tmpfs /tmp:rw,nosuid,size=512m \
      -v "$COMPOSITION:/composition:ro" -v "$PWD/refinery.tar:/refinery.tar:ro" \
      -v "$PREPARED_DSPY:/deps:ro" -v "$PINNED_TETHER:/tether:ro" \
      -v "$PINNED_GIT:/usr/bin/git:ro" -w /composition \
      -e HOME=/tmp -e HF_HUB_OFFLINE=1 -e DSPY_CACHEDIR=/tmp/dspy \
      -e LITELLM_LOCAL_MODEL_COST_MAP=True -e GIT_CONFIG_NOSYSTEM=1 \
      -e PYTHONDONTWRITEBYTECODE=1 \
      python@sha256:0e58fc4a4575979bfce26735236422a48b38dae99d72b9d72a15e8e3fe0f7f93 \
      python -B $optimize tools/signed_invoice_bootstrap.py /refinery.tar /tether "$mode" || exit 1
  done
done
```

The utility checks the exact Refinery archive, dependency inventory and invoice
scenario before loading DSPy. It reuses the signed trial's records, correction,
materialized grants and scripted usage. A second SQLite connection reads the five
actual settled calls and a fresh owner reads the bound item receipts. The scorer
requires both the exact match and the ambiguous refusal. The degraded arm must
fail this floor. The withdrawal and denied arms must produce zero attempts.
All price and time entries describe the scripted fixture.
