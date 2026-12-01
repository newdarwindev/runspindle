# Invoice recovery with SmolLM2-135M-Instruct

The single preregistered repeat produced no recovery verdict in either arm. Each of eight synthetic cases ran once with native controls and once with the Browser journal. Every model call completed, generated 32 tokens and returned text that the action decoder rejected on turn one. All 16 decoded outputs have the same SHA-256. No trial advanced to observe, resume, report Verified or retain Unknown. The experiment yields no estimate of the advantage of either strategy. An efficacy study needs a separately frozen instruction-following check showing that the model can return an allowed action before comparing recovery behavior. [Issue #113](https://github.com/newdarwindev/runspindle/issues/113)

| Measured across eight cases per arm | Native | Journal |
| --- | ---: | ---: |
| Predeclared arm rows observed | 8 | 8 |
| Completed inference calls | 8 | 8 |
| Accepted decisions | 0 | 0 |
| Input / generated tokens | 1,787 / 256 | 1,787 / 256 |
| Summed controller wall time, seconds | 66.830 | 66.938 |
| Summed adapter process CPU time, seconds | 62.382 | 62.626 |
| Summed generation and decoding CPU time, seconds | 7.377 | 7.562 |
| Recovery reads / POSTs | 0 / 0 | 0 / 0 |

Each controller measurement covered a fresh decision worker, including cold model loading. Individual arms took 8.176–8.681 seconds. The independent ledger recorded seven original POSTs and six existing writes per arm across the eight planted interruption states. It recorded zero duplicates, unauthorized writes, unauthorized write attempts or false success claims. Every claim is “No verdict.” The absence of recovery actions accounts for the zero incident counts. Human recovery time and monetary cost were unmeasured. Provider calls numbered zero.

## Frozen inputs and local execution

The code, model configuration, runtime fingerprint and schedule were committed before outcomes at `8a1835b76c1f543eb60f0fbcc624749135185a9e`, based on the paired fixture at `ec25df198b07e556c881d73528286a385a67e4c8`. Every pair shared its arguments, permissions, seed and prompt bytes. The native/journal order alternated by case. The profile fixed one repeat, up to eight decisions, 4,096 cumulative input and output tokens and a 120-second deadline per arm. Greedy CPU FP32 decoding used one thread, the pinned tokenizer’s chat template and at most 32 generated tokens per call. The controller reaps a worker crossing the deadline. Each observed call fit its budget. [Frozen profile](invoice-cpu-profile.json) · [Preregistration and runtime hashes](invoice-cpu-preregistration.json) · [Adapter](../../tools/invoice_cpu_trial.py)

The Apache-2.0 public checkpoint came from HuggingFaceTB at Git revision `12fd25f77366fa6b3b4b768ec3050bf629380bac`. The adapter verified the exact model card, tokenizer, safetensors, configuration and other allowlisted files before execution. It loaded local files with Python 3.13.18, Torch 2.15.0 and Transformers 5.24.1. A clean environment pointed the home, scratch and caches at disposable directories. The macOS sandbox applied `(deny network*)` to the controller and every worker. IPv4 and IPv6 loopback connect canaries had to return EPERM. Each fixture had a separate disposable destination. [Pinned upstream](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct/tree/12fd25f77366fa6b3b4b768ec3050bf629380bac)

The runtime generated an exclusive preregistration file with `python -m tools.invoice_cpu_trial prepare MODEL WORK` inside the sandbox. The corresponding `run MODEL WORK` invocation required an exact match with the frozen model, runtime, code and schedule. A fresh output directory guarded the single execution. The adapter recorded tensor token counts, process timings and output digests. It discarded decoded answer text after strict JSON parsing. The retained evidence cannot distinguish malformed JSON from a syntactically valid but disallowed proposal or establish whether a larger output cap would have helped. The matched-arm pilot did not tune the prompt, repair responses or repeat failed rows.

The result SHA-256 is `ccea5917f549924ac58af8b661587d9b6d78828fc01fca188feae9a6c8e00754`. Its 16 trial records preserve all 32 model start and finish events and the independent destination score for every row. To audit the checked-in receipts without loading weights or contacting a service, run the command below from the repository root. [Results](invoice-cpu-results.json)

```sh
python3 -m unittest discover -s tests -p 'test_invoice_cpu_receipt.py' -v
```
