# Linux local-model capability preflight

Status: prepared and preregistered; no inference has run on Linux. This gate
qualifies only the pinned local model/runtime/tokenizer combination. It does
not satisfy the invoice efficacy comparison in issue #170.

## Pins and isolation

The Q5_K_M GGUF is pinned to
[`Qwen/Qwen2.5-1.5B-Instruct-GGUF@91cad51170dc346986eccefdc2dd33a9da36ead9`](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/91cad51170dc346986eccefdc2dd33a9da36ead9)
with weight SHA-256
`b46661073c18e5b56a41fa320975f866a00def1ff08feef4718e013258896f8c`.
The upstream tokenizer is separately pinned to
[`Qwen/Qwen2.5-1.5B-Instruct@989aa7980e4cf806f80c7fef2b1adb7bc71aa306`](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct/tree/989aa7980e4cf806f80c7fef2b1adb7bc71aa306).
The runtime is the upstream
[`llama.cpp b12894 Ubuntu x64 CPU archive`](https://github.com/ggml-org/llama.cpp/releases/tag/b12894),
corresponding to source commit
`ba16f3f8c9ba560657c211d507039c3856d38d05`.

The preflight renders the eight synthetic capability cards with the pinned
chat template and tokenizer. It compares every upstream token sequence with
`llama-tokenize`, then makes at most one 32-token greedy CPU completion per
card at context 256. Expected choices remain controller-only. The frozen
global cap is eight model calls, 256 generated tokens, the exact sum of frozen
input tokens plus those 256 output tokens, 120 seconds per card and 960 seconds
total. Monetary spend and provider calls are fixed at zero. The scorer requires
eight legal action responses, at least seven exact choices, and one correct
example for every action.

Each native child runs in a bubblewrap network namespace with the host
filesystem and staged assets read-only, temporary storage private to the
sandbox, no credentials in its environment, and no provider endpoint. The
controller independently checks the namespace, routes and IPv4/IPv6 canaries.
Each child has a 120-second deadline, a 1 MiB combined output limit, a 2.25 GiB
peak RSS ceiling, and host memory-pressure checks. Any missing measurement,
runtime drift, tokenizer disagreement or failed capability threshold stops
the gate. The process group is killed and reaped on cancellation.

The exact prompts, token digests, source hashes, executable tree, model digest,
tokenizer tree, runtime manifest and eight-card schedule are bound by
[`invoice-linux-capability-preregistration.json`](invoice-linux-capability-preregistration.json).
That file was generated before the first Linux model call. A separate paired
invoice preregistration will bind the outcome and will be committed before
starting any invoice efficacy arm.
