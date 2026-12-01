# Paired prompt controller memory

The lighter controller used 244.0–245.4 MiB less resident memory after rendering the same 31 requests in three fresh process pairs. Each process ran offline with bytecode writes disabled and its interpreter, packages, tokenizer, model and native runtime write-denied. The memory values below describe the Python controller. Host admission and native worker RSS are measured separately. [Measured rows and exact identities](invoice-paired-reference-rss.json)

| Fresh pair | Transformers reference | Lightweight reference | Reduction |
| --- | ---: | ---: | ---: |
| 1 | 353.625 MiB | 109.609 MiB | 244.016 MiB |
| 2 | 355.062 MiB | 109.656 MiB | 245.406 MiB |
| 3 | 354.250 MiB | 109.109 MiB | 245.141 MiB |

The archived controller loaded Transformers and Torch to format and tokenize two messages. The replacement loads Jinja2 3.1.6 and tokenizers 0.23.3. It renders the chat template from the pinned upstream tokenizer configuration with one system message, one user message and the assistant generation prefix. The tokenizer reads the pinned tokenizer.json and adds no extra special tokens. Both implementations produced identical prompt bytes and complete token ID sequences for every retained paired turn. The 19 historical outputs were also compared directly against the original saved prompt bytes and ID lists emitted by the pinned native tokenizer.

The reproducible probe covers the 19 historical turns, eight synthetic histories of length zero through seven, and four message pairs containing empty strings, newlines, Unicode, braces and literal special-token markers. The regression test checks rejection of malformed message lists, roles, content and extra fields. An independent review additionally checked the two earlier eight-card input sets and the first prompt of the later admission stop. That last prompt matches historical turn one; the stopped schedule launched no tokenizer worker.

From the repository root, run each command in a fresh process inside the pinned no-network, read-only runtime sandbox. Supply the verified local tokenizer directory. The probe emits current RSS after initialization and rendering, kernel-reported peak RSS, and the digest of the 31 output identities. An independent fresh runtime snapshot before and after the probe group yielded the same digest. The full installed package tree includes tokenizers, Jinja2 and MarkupSafe and their native extensions.

```sh
python -B -m tools.invoice_prompt_probe historical "$TOKENIZER_DIR"
python -B -m tools.invoice_prompt_probe candidate "$TOKENIZER_DIR"
```

A future schedule must freeze the new source and reference configuration. On this candidate, the eight initial task objects, seeds, ordering, capsule, model, native runtime, fixture and scorer match the archived schedule. For each actual turn, the executor renders the complete ordered history and requires the pinned native tokenizer's IDs to match the reference before generation. It retains the 3.5 GiB worker admission floor, 2.25 GiB worker RSS limit and all per-decision limits. The prelaunch 4.0 GiB sustained check is external to the controller. The measured process savings do not establish that a host can sustain that threshold or complete an efficacy run. The two fresh-worker cases in the prospective ten-case fixture belong to a separate schedule.

The archived 16-arm preregistration still identifies its original controller. No efficacy arm or model generation ran during this comparison. [Archived corrected schedule](invoice-paired-native-batch-report.md)
