# Linux readiness check for matched invoice trials

Status: **not run**. This is an environment readiness record, not a model
trial, efficacy result, or substitute for the acceptance criteria in issue
[#170](https://github.com/newdarwindev/runspindle/issues/170).

## Frozen source and asset references

- Composition source: `776e9f1051a9982dc5d9a238d14c9e283e9b850d`.
- Native runtime source: llama.cpp `ba16f3f8c9ba560657c211d507039c3856d38d05`,
  checked out from the upstream repository in a persistent source checkout.
- The existing preregistered model is Qwen2.5-1.5B-Instruct Q5_K_M, SHA-256
  `b46661073c18e5b56a41fa320975f866a00def1ff08feef4718e013258896f8c`,
  1,285,494,304 bytes. It was not downloaded or loaded.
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

## Resume conditions

Before any model inference, restore at least 30 GiB free on root without
touching protected logs, reduce host memory/swap pressure, provide the required
build and tokenizer dependencies through the documented `/srv/builds` paths,
and create a new Linux-specific preregistration binding the watchdog,
measurements, executable, model, tokenizer tree, fixture, scorer, budgets and
schedule. Requalify runtime resource use on this host before running the paired
schedule. Keep the original macOS preregistration and results unchanged.

This check adds no evidence for exact completion, false confirmations,
duplicate or unauthorized writes, latency, cost, or active recovery effort.
Issue #170 remains open.
