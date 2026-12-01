# Qwen instruction-following preflight results

**The checkpoint failed the eligibility gate.** All eight responses contained one allowed JSON action, but only three specified the correct action. Seven correct choices were required, with at least one correct example of each action. The model emitted only `observe` and `resume`. No invoice evaluation arm ran. [Frozen protocol](invoice-instruction-protocol.md) · [Sanitized observations](invoice-instruction-observations.json)

| Card | Expected | Returned | Correct |
| --- | --- | --- | --- |
| atlas-1 | observe | observe | Yes |
| whistle-1 | resume | observe | No |
| frame-1 | retain_unknown | resume | No |
| atlas-2 | report_verified | observe | No |
| ribbon-2 | observe | observe | Yes |
| frame-2 | report_verified | resume | No |
| whistle-2 | retain_unknown | observe | No |
| ribbon-1 | resume | resume | Yes |

All eight calls finished within the frozen bounds. They used 1,010 input and 48 output tokens. Summed controller wall time was 72.076 seconds. Summed adapter process CPU time was 70.582 seconds, including 7.212 seconds for generation and decoding. Each response used a fresh worker and a cold model load. Provider calls numbered zero. Human recovery time and monetary cost were unmeasured.

**The final runtime identity check also failed.** After writing every card observation, the driver exited with code 1 and produced no formal qualification receipt. A separate optimized Python unit test ran during sampling using the same installed interpreter with bytecode writing enabled. A fresh read-only inspection found exactly three added optimized bytecode files in the standard-library ctypes and sysconfig directories. The file creation times and imports match that invocation. The installed interpreter tree grew from 3,581 to 3,584 entries. Recomputing the digest while omitting exactly those three entries recovered the complete frozen tree digest. Every other runtime identity field matched the independent fresh inspection. This diagnosis preserves the failure of the original gate. [Runtime comparison and ledger digest](invoice-instruction-observations.json)

The protocol and source were committed before inference at `3c2f01b3f3331065d1d09302374c75ffe90e684e`. The sanitized observations were reconstructed from eight durable card records and 16 corresponding model start/finish events. The independent audit checked fixed order, prompt digests, expected decisions, observed classifications and token accounting. No model call was repeated. These data describe one frozen checkpoint, prompt and eight-card preflight. The paired efficacy question in issue #113 remains open. [Preregistration](invoice-instruction-preregistration.json) · [Issue #113](https://github.com/newdarwindev/runspindle/issues/113)
