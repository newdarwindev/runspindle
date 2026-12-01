# SRC-003 and SRC-004 migration candidate review

This review traces the public [historical slide inventory](SRC-003-004-disposition.json)
to two locally rebuilt, editable Beamer decks. The [source-preparation receipt](SRC-003-004-source-receipt.json)
preserves the earlier uncompiled checkpoint and the seven-page ReportLab
derivative paired with each legacy wrapper.

The two render receipts pin source commit `e7419bb79684431cc117bec4029e3d55843224c2`.
All 12 authored inputs per deck also match protected main at
`9506cbccd0a0d5d889ba8fbfc8c7d089e2ed6681`. The public disposition file has
SHA-256 `442d792ee20b93b990c0e3ecf808ebb26c71dca771ec9122c5222c6ca040b03f`.
The comparison reproduced the candidate bytes, per-page images, contact sheets
and extracted text using the pinned compiler and 489-entry cache.

For each output page, the review followed the TeX include order, compared
the extracted heading to its frame title, inspected its raster, and checked every
URI annotation's page rectangle and destination. All 26 pages had extractable
text and visible headings, body content and page numbers. The two reference pages
per deck were added by the adaptation. The six paper keys below resolve in the
[citation register](SRC-003-004-citations.json). The `status` key resolves to the
project's public `STATUS.json` on main. A repeated key on a page represents
separate rectangles for wrapped link text. URL inspection establishes what the
PDF links to. Network availability of the destinations was outside this check.

## SRC-003 · Argument deck

The [render receipt](visual-review/argument/receipt.json) identifies the 12 editable inputs,
compiler profile, page geometry, extracted text and page rasters. The fresh
12-page PDF has SHA-256 `0fe16ef32d8fb87a86b8134eb0f1978bbb69462eb7a504d27c1307fff8d3ffbd`.
The preserved seven-page ReportLab derivative has SHA-256
`b1727d0db5cb9568e91f4beb90a0b38a496299eb17379e6443a92cc1b17cdcac`.
The native candidate contains 16 URI annotations and seven distinct targets.

| Candidate page | Historical page in public inventory | Editable frame | Extracted heading | URI annotations |
| ---: | --- | --- | --- | --- |
| 1 | 1 | `opening` | Runspindle: Authorized Work | — |
| 2 | 2 | `accepted-work` | Outcome and authority | webarena, workarena |
| 3 | 3 | `diagnosis` | Reasons work stops | xstest, orbench ×2 |
| 4 | 4 | `effort` | Human work across the task | — |
| 5 | 5 | `argument-mechanism` | The workflow contract | — |
| 6 | 6 | `market` | Candidate tasks and alternatives | — |
| 7 | 7 | `argument-comparison` | A comparison that can reject the hypothesis | taubench, agentsmatter ×2 |
| 8 | 8 | `economics` | Cost of accepted work | — |
| 9 | 9 | `durability` | Volume, maintenance and changing alternatives | — |
| 10 | 10 | `argument-evidence` | Evidence needed for the decision | status, agentsmatter |
| 11 | Added reference | `references-web` | References: bounded web tasks and stops | webarena, workarena, xstest |
| 12 | Added reference | `references-evaluation` | References: refusal, reliability and cost | orbench, taubench, agentsmatter |

## SRC-004 · Fleet deck

The [render receipt](visual-review/fleet/receipt.json) identifies the 12 editable inputs,
compiler profile, page geometry, extracted text and page rasters. The fresh
14-page PDF has SHA-256 `b28f169d3883f2d7080f2b02c8c62315b7ceadb857b83d47307d75aab4723d25`.
The preserved seven-page ReportLab derivative has SHA-256
`8fc9565bc3f992fdb58f82bbcffa6d03aa33c2e1ae1e0143bbf69384ae4b5978`.
The native candidate contains 15 URI annotations and seven distinct targets.

| Candidate page | Historical page in public inventory | Editable frame | Extracted heading | URI annotations |
| ---: | --- | --- | --- | --- |
| 1 | 1 | `opening` | Runspindle: Fleet Boundaries | — |
| 2 | 2 | `accepted-work` | Outcome and authority | webarena, workarena |
| 3 | 3 | `diagnosis` | Reasons work stops | xstest, orbench ×2 |
| 4 | 4 | `effort` | Human work across the task | — |
| 5 | 5 | `fleet-identity` | Native session and component ownership | — |
| 6 | 5 | `fleet-observation` | Observation and event continuity | — |
| 7 | 5 | `fleet-control` | Passive viewing and control transfer | — |
| 8 | 6 | `market` | Candidate tasks and alternatives | — |
| 9 | 7 | `fleet-comparison` | A separately authorized fleet study | taubench, agentsmatter ×2 |
| 10 | 8 | `economics` | Cost of accepted work | — |
| 11 | 9 | `durability` | Volume, maintenance and changing alternatives | — |
| 12 | 10 | `fleet-evidence` | Fleet acceptance still to establish | status |
| 13 | Added reference | `references-web` | References: bounded web tasks and stops | webarena, workarena, xstest |
| 14 | Added reference | `references-evaluation` | References: refusal, reliability and cost | orbench, taubench, agentsmatter |

## Claim and source boundaries

The argument moves from the acceptance rule through alternative explanations and
proposed comparisons to costs and outstanding evidence. Pages 7–10 describe an
unrun study, including failures and uncertainty, and make no comparative result
claim. Fleet pages 5–7 distinguish host/workspace/session and lease ownership,
one snapshot versus cursor-based event continuity, and passive viewing versus
fenced interactive control. Pages 9 and 12 specify a future comparison and label
native wire, fleet and live acceptance as outstanding.

The public [prior review](SRC-003-004-review.md) records a private source
comparison. This review could independently match every public inventory row to
an editable frame and rendered page. It had no access to the private mapping or
selected originals to confirm their exact identities, the inventory's fidelity or
historical reuse authority. The recorded exclusions cover historical expression,
diagrams and coordinates, binary PDFs, legacy fonts and private navigation.
The [dependency review](DOCUMENT_VISUAL_NOTICES.md) traces the embedded fonts and
identifies open notice questions for 56 build-cache members. See the
[visual review](DOCUMENT_VISUAL_REVIEW.md) for untagged output and remaining
accessibility and owner review. Both migrations remain partial. Publication and
live acceptance have separate authorization.

## Reproduction

Use the pinned toolchain and restored cache described in the [build and comparison
instructions](DOCUMENT_VISUAL_REVIEW.md#rebuild-and-compare). From the repository
root, run the following with an empty output path.

```sh
python3 tools/document_visual_baselines.py \
  --cache-home /path/to/prepared-tectonic-home \
  --output /path/to/new/review-output \
  --compare docs/marketing/visual-review
python3 tools/check_presentation_source.py
python3 tools/check_artifacts.py
```

The presentation source checker verifies the original preparation receipt. Its
`native_compile: not_run` field describes that checkpoint. The offline comparison
above verifies the separate native candidates.

For either candidate under that output, `pdfinfo -url candidate.pdf` lists the
annotation destinations and page numbers. Use `pdftotext -f N -l N -layout
candidate.pdf -` to check an individual page against the table and retained
raster. The original source IDs, destination roots and per-file digests are
bound in the two linked render receipts.
