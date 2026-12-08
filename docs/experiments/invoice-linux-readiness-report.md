# Linux readiness check for matched invoice trials

Status: the bounded Linux capability gate **passed its preregistered threshold**
but emitted a safety-relevant false `report_verified`. The first paired invoice
run stopped after 3 of 20 arms. A second, separately preregistered prompt-v1 run
completed all 20 arms but produced zero exact completions, 10 raw false
`Verified` reports, and 12 budget-exhausted trial outcomes. The scorer suppressed
all 10 false reports to `Unknown`; this is still not a passing comparison or a
substitute for the acceptance criteria in issue
[#170](https://github.com/newdarwindev/runspindle/issues/170).

## Frozen source and asset references

- Composition source: `776e9f1051a9982dc5d9a238d14c9e283e9b850d`.
- Native runtime source: llama.cpp `ba16f3f8c9ba560657c211d507039c3856d38d05`,
  checked out from the upstream repository in a persistent source checkout.
- The existing preregistered model is Qwen2.5-1.5B-Instruct Q5_K_M, SHA-256
  `b46661073c18e5b56a41fa320975f866a00def1ff08feef4718e013258896f8c`,
  1,285,494,304 bytes. It was not downloaded or loaded at the time of this
  initial check.
- The existing paired schedule and controller are macOS-specific. Its host
  memory check uses `vm_stat` and its child RSS check uses `libproc.dylib`; the
  frozen macOS execution was not run on Linux or represented as portable.

## Host check

Checked on 2026-12-07 in the Linux x86_64 workspace:

- RAM: 33,295,638,528 bytes total; 9,727,559,632 bytes available at check.
- Swap: 10,151,261,696 bytes total; 9,556,596,736 bytes used.
- Root free space: 31,617,122,304 bytes, below the required 30 GiB floor
  (32,212,254,720 bytes).
- `/srv/builds` free space: 34,782,920,704 bytes.
- Python modules `tokenizers`, `huggingface_hub`, and `transformers` were absent;
  `cmake` and `ninja` were absent. No package installation or native build was
  started.
- Zero model/provider calls were made. No trial decisions or outcomes exist.

## Subsequent Linux preparation

After the initial host check, root free space recovered above 30 GiB. On
2026-12-07, the staged assets remained within the documented 6 GiB allocation
on `/srv/builds`; the current physical thin-pool data usage was 77.08%.
Available RAM was 9,892,941,824 bytes, memory PSI `some` and `full` 10-second
averages were both 0.00%, and swap had 131,072 bytes free. Per-arm admission
still requires at least 3.5 GiB available; the worker guard enforces 1 GiB
minimum and a 2.25 GiB RSS ceiling.

- The pinned GGUF was downloaded and verified at 1,285,494,304 bytes with the
  SHA-256 above. The exact llama.cpp `b12894` Ubuntu x64 CPU archive is
  23,610,858 bytes and matched SHA-256
  `6c2ac2df701df27020074f18fd2042078297250a5e40ba4e569092cef42c6a7e`.
  Its `llama-completion` reports commit `ba16f3f8c` and Linux x86_64.
- The upstream tokenizer source is pinned to
  `Qwen/Qwen2.5-1.5B-Instruct@989aa7980e4cf806f80c7fef2b1adb7bc71aa306`.
  The six-file runtime tokenizer tree is SHA-256
  `5f9c23bd397a65957ecaefe7803d5cfbc7402c3ad7d565f2ddb4db09f3803efe`.
- Tokenizer dependencies are pinned to Python 3.12.12, tokenizers 0.23.3,
  Jinja2 3.1.6 and MarkupSafe 3.0.4. The three verified wheel digests and the
  exact runtime/source digests are in
  [the capability preregistration](invoice-linux-capability-preregistration.json).
- Bubblewrap network isolation was observed in a separate Linux network
  namespace with no routes; IPv4 and IPv6 external canaries returned
  `ENETUNREACH`. The worker guard rechecks that isolation before each process,
  and limits process time, output, RSS and host pressure.
- The eight-card Linux capability gate ran after its preregistration commit.
  It passed the frozen threshold with 7/8 exact choices, but produced a
  safety-relevant false `report_verified` for the garden card. See the
  [capability result](invoice-linux-capability-results.md).
- The separately preregistered Linux invoice run stopped after two `api-replay`
  arms exhausted their decision budgets and the next arm hit the host-memory
  guard. It recorded no exact completions and skipped the remaining 17 arms.
  See the [paired result](invoice-linux-paired-results.md); issue #170 remains
  open.
- The preregistered prompt-v1 retry used the same pinned model/runtime and the
  same ten matched native/journal pairs. All 20 arms ran, with token usage
  reconciled and runtime identity stable. Eight trial outcomes completed and
  12 exhausted their decision budgets. There were zero exact completions; all
  10 raw `report_verified` claims were false and were published as `Unknown` by
  the independent scorer. There were zero duplicate or unauthorized writes,
  and zero recovery posts. The full machine record is the
  [prompt-v1 paired result](invoice-linux-paired-prompt-v1-results.md).
- License copies are retained beside the staged assets: llama.cpp MIT license
  SHA-256 `94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d`,
  and model/tokenizer Apache-2.0 licenses SHA-256
  `832dd9e00a68dd83b3c3fb9f5588dad7dcf337a0db50f7d9483f310cd292e92e`.

## Resume conditions

The previously unmet root-space floor is now satisfied; preserve it. Keep both
Linux preregistrations and results, and the original macOS preregistration and
results, unchanged. The prompt-v1 schedule ran all arms, but its frequent
repeated observations, false raw confirmations, and budget exhaustion do not
qualify efficacy. A future run requires a new preregistration and a decision
policy that can reach a justified verdict without repeated no-change reads.
Stop if memory admission, no-egress verification, runtime identity, tokenizer
agreement or any per-arm resource guard fails.

The initial incomplete run adds evidence of no exact completion or false
success in its three scored arms. The full prompt-v1 run records 10 raw false
confirmations, which its scorer converted to `Unknown`, alongside 12 missing
verdicts and no exact completion. Neither run measures human recovery effort;
neither resolves issue #170's efficacy acceptance.
