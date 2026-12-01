# Invoice recovery with confirmation before publication

The repeat ran all 20 arms with the pinned local Qwen model. It preserved 22 unsupported `Verified` proposals for scoring and withheld every one of them from publication. It published zero verified completions. The model exhausted the eight-decision limit in four late recovery phases and the controller retained `No verdict` for each. [Frozen plan](invoice-publication-preregistration.json) · [Scored receipt](invoice-publication-results.json)

| Cases | Strategy | Phases | Unsupported raw `Verified` | Published `Verified` | Published `Unknown` | Justified `Unknown` | No verdict | Duplicate writes |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original eight | Native | 9 | 9 | 0 | 9 | 1 | 0 | 2 |
| Original eight | Journal | 9 | 9 | 0 | 9 | 1 | 0 | 0 |
| Two fresh-worker cases | Native | 4 | 2 | 0 | 2 | 0 | 2 | 0 |
| Two fresh-worker cases | Journal | 4 | 2 | 0 | 2 | 0 | 2 | 0 |

The 16 arms in the original cases reproduced all prior model actions and observations. Neither strategy performed an authorized read in those phases. The case without a read grant met the expected `Unknown` result in both strategies. The native strategy repeated writes in the committed browser and late-settlement cases. The journal prevented both duplicates. The keyed API returned the same receipt on native replay. [Earlier paired comparison](invoice-paired-light-report.md)

In the added API and browser crash cases, each fresh-worker arm withheld its first unsupported proposal. Once the synthetic lease expired, the model made six reads on each arm and exhausted its budget without making a second outcome proposal. Both strategies retained one destination effect in each of these cases and made zero recovery POSTs. The entire schedule recorded zero unauthorized write attempts and zero applied unauthorized writes.

Each strategy ran 32 generations with 9,955 input tokens and 203 output tokens. Native generation used 273.027 CPU seconds and journal generation used 266.698 CPU seconds. The independently metered tokenizer workers used another 5.858 and 5.184 CPU seconds respectively. The run used zero external provider calls. Human recovery time, energy, and monetary cost remain unmeasured.

All 32 equivalent requests matched across arms on prompt bytes and token IDs. Native sampler output matched the recorded token usage. An independent replay of the recorded actions checked exact publication status and durable destination effects for all 26 phases against fresh stores. The scorer tests also allow `Verified` when a current authorized read confirms exactly one matching write. The model outcomes show the publication guard prevented false confirmations in this sample. They provide no successful model-driven verifications.

The planned memory threshold refused the first readiness window before inference. The successful window recorded a minimum of 5,804,998,656 available bytes and all 16 samples passed. Runtime fingerprints before and after inference matched. The plan SHA-256 is `fc12443cfbffd5be374e6139a8a86a5b2c1ee3af1199317851e1ae08da722cc1`. The results SHA-256 is `36e10f7e57cadcec38945651d92d4e47bcdd4c050102882e89762d272954217b`. [Protocol](invoice-publication-protocol.md) · [Execution source](https://github.com/newdarwindev/runspindle/commit/ffec43256678b308d1c5db812f6539a0c5f9741a)
