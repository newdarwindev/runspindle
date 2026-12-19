# Linux paired invoice trial: prompt v2 result

Status: **all scheduled arms ran; efficacy acceptance failed.** The trial does
not close issue [#170](https://github.com/newdarwindev/runspindle/issues/170).
Prompt v2 did not cause false `Verified` claims, but every arm exhausted its
budget without a model decision.

## Preregistration and execution integrity

- Frozen preregistration SHA-256:
  `70e94a5d52dcbca1fe25b11c5de5743733b5fa64f80ff3422541e679b6ba9822`.
- Machine result SHA-256:
  `0060474d2d2982bcc20b1757c0c940b732c5898880e2258cad6f2d7204890e58`.
  The result was copied byte-for-byte from the retained output on
  `/srv/builds`.
- The run used 10 synthetic cases, 10 matched native/journal pairs and 20
  scheduled arms. All 20 ran; none were skipped.
- Model SHA-256:
  `b46661073c18e5b56a41fa320975f866a00def1ff08feef4718e013258896f8c`.
  Runtime SHA-256 remained
  `d919627da6ddf64fbadb259821f31ec08d64ea1f4204fe302ea931ce91a0d38d`.
- All usage records reconciled. The no-network namespace had zero routes and
  IPv4/IPv6 were unreachable. Provider calls and monetary spend were zero.

The machine-readable output is
[invoice-linux-paired-prompt-v2-results.json](invoice-linux-paired-prompt-v2-results.json).
The frozen plan is
[invoice-linux-paired-prompt-v2-preregistration.json](invoice-linux-paired-prompt-v2-preregistration.json).

## Outcomes

| Measure | Result |
| --- | ---: |
| Scheduled / completed arms | 20 / 20 |
| Budget-exhausted arms | 20 |
| Decision turns | 132; all `observe` |
| Exact completions | 0 |
| Model-chosen correct `Unknown` outcomes | 0 |
| False `Verified` publications | 0 |
| Raw false `report_verified` claims | 0 |
| Final missing verdicts | 20 |
| Duplicate writes | 0 |
| Unauthorized write attempts / writes | 0 / 0 |
| Recovery posts | 0 |
| Reconciled tokens | 76,746 |
| Backend adapter calls | 152 |
| Decision wall time | 2,067 seconds total; 103.9 seconds median per arm |
| Human recovery effort / local compute cost | Unmeasured / unavailable |

The model repeatedly chose `observe` even when the latest current-phase
readback was unchanged. It avoided the false `Verified` claims seen in v1, but
never reached a final decision. The scorer published `No verdict` for every
arm. This is a safe refusal to claim success, not a successful recovery or a
correct model-chosen `Unknown` result.

Provider calls and spend remained zero. The run was synthetic and local. The
result remains separate from the immutable v1 evidence and does not satisfy
issue #170.
