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
