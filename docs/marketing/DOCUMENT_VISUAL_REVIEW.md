# Paper and deck visual review

These review candidates cover the current editable TeX for the paper, argument
deck and fleet deck. Each document has its own input and output hashes,
page geometry, extracted reading text and contact sheet. The candidate build
preserves the published PDFs and the existing source-disposition maps.

| Source | Pages | Visual reference | Text alternative | Evidence |
| --- | ---: | --- | --- | --- |
| [Research paper](runspindle-paper.tex) | 12 | [Contact sheet](visual-review/paper/contact-sheet.png) | [Reading text](visual-review/paper/text.txt) | [SRC-002 receipt](visual-review/paper/receipt.json) |
| [Argument deck](argument.tex) | 12 | [Contact sheet](visual-review/argument/contact-sheet.png) | [Reading text](visual-review/argument/text.txt) | [SRC-003 receipt](visual-review/argument/receipt.json) |
| [Fleet deck](fleet.tex) | 14 | [Contact sheet](visual-review/fleet/contact-sheet.png) | [Reading text](visual-review/fleet/text.txt) | [SRC-004 receipt](visual-review/fleet/receipt.json) |

The fleet deck gives separate frames to native identity, event continuity and
passive viewing versus fenced control. The cost slides preserve the original
accounting definitions, including the undefined unit-cost case at zero accepted
outcomes. The paper retains the synthetic economics illustration and its
applicable source disposition.

The first render showed body prose starting on the line occupied by several
slide tables. The updated editable fragments end those table paragraphs before
applying vertical spacing. The archived ReportLab deck exports remain at their
original paths. The authored-source receipts still distinguish them from these
offline TeX candidates.

## Rebuild and compare

Use macOS arm64 and the exact local binaries and prepared Tectonic cache bound
by [the render profile](document-visual-toolchain.json), with Python 3.13 and
Pillow 12.2.0. The prepared cache is a prerequisite. The command checks every
file digest and uses a private scratch copy. The third-party bundle, cache and
fonts are external dependencies.

```sh
python3 tools/document_visual_baselines.py \
  --cache-home /path/to/prepared-tectonic-home \
  --output /path/to/new/review-output \
  --compare docs/marketing/visual-review
```

Compilation uses Tectonic's cached, untrusted mode inside the macOS sandbox.
Network access is denied, the source and cache are read-only, and writes go
to disposable build output. The command emits each compiled PDF, PNG for
every page, contact sheet, extracted text and evidence receipt. It compares
the hashes and recorded results against the retained reference set.
Keep any locally generated PDFs required for a review, then remove the
scratch output.

## Review state

The captured pages and slides fit their native geometry. The lane verifies
text bounds, records minimum extracted word-box heights for review, inventories
embedded fonts and validates the exact external link targets against the source
citations. It records untagged PDFs separately; the extracted text offers a
review aid and carries no reading-order conformance claim.

The notes on the paper's Latin Modern fonts also identify the applicable
font package license. The decks also embed a Computer Modern subset from the
prepared bundle. The committed reference set contains raster images and text.
The local PDF bytes are bound in the receipts.
[Latin Modern notices](SRC-002-NOTICES.md) · [Computer Modern package](https://ctan.org/pkg/cm)

These references await independent baseline approval and dependency-notice review.
Document migration, artifact publication approval and runtime acceptance remain
open.

## Independent review of the retained candidates

Reviewed the three contact sheets at composition `9506cbccd0a0d5d889ba8fbfc8c7d089e2ed6681`.
They cover all 38 pages. The review also inspected full-page images of the
paper's figures and economics section, the argument deck's contract, costs
and references, and the fleet deck's ownership, continuity, control and study
slides. At 200% raster magnification, the paper's figure 4 arrows, the
argument deck's cost denominator and the fleet deck's control rows remained
readable. Native PDF zoom and assistive-technology navigation of the three
candidate PDFs remain unverified.

| Artifact | Draft disposition | Difference from the preserved publication |
| --- | --- | --- |
| SRC-002 paper | Retain the 12-page reference for layout review. | Both versions are US Letter, 612 × 792 pt. A fresh 110 dpi raster of the preserved PDF differs from the candidate on all 12 pages. The synthetic example spans pages 6–7 with different line breaks. |
| SRC-003 argument deck | Retain the 12-slide TeX reference for review. Use the full-size slides when reviewing citations. | The preserved seven-slide, 960 × 540 pt ReportLab export and the candidate's 453.54 × 255.12 pt frames both use 16:9. The TeX version adds structured comparison, cost and reference frames. Align by the source disposition map. |
| SRC-004 fleet deck | Retain the 14-slide TeX reference for review. Keep the separate identity, event and control frames. | The preserved seven-slide, 960 × 540 pt export becomes 14 frames of 453.54 × 255.12 pt. Slides 5–7 now separate three control questions and slides 13–14 contain references. |

**Paper.** The single-column body and numbered headings are legible at page
width. Figures 3 and 4 on page 4 each have their own caption immediately below
the table. The reader must resume the preceding paragraph after the page-top
figure. Page 6 defines the currency period, costs and accepted-completion
denominator. Its worked example continues on page 7 and explicitly reports
undefined unit cost for zero accepted completions. The visual and extracted
text preserve those conditions. The economics paragraph labels its ten attempts
and 20 USD total cost as a synthetic illustration. References occupy pages 11–12. The receipt records 18
distinct external link targets and an 8.847 pt minimum extracted word-box
height. [Paper receipt](visual-review/paper/receipt.json)

**Argument deck.** Slide 5's two-column table ends before the Console and
Refinery paragraph begins. On slide 8 the equation, symbol key, same-period
cost requirement and zero-denominator rule read in sequence. Slides 11–12
retain legible citation titles and scope limits at full image width. Small
footers and source qualifications are difficult to read in the contact sheet.
The extracted text preserves label/value rows through horizontal spacing.
It does not encode semantic table headers. The receipt records seven external
link targets and a 5.308 pt minimum word-box height. [Argument receipt](visual-review/argument/receipt.json)

**Fleet deck.** Slide 5 ties host selection to an explicit workspace, session
and lease epoch. Slide 6 distinguishes a point-in-time observation from a
sequenced event history. Slide 7 gives passive observers no keyboard or
pointer authority and requires a newly fenced lease for takeover. Those
distinctions remain legible in the extracted rows and use words as well as
layout. Slide 9 states the study denominators, and slide 10 carries the
undefined-at-zero cost rule. The visible references describe proposed behavior
and display no private host topology. The receipt records seven external link
targets and a 5.308 pt minimum word-box height. [Fleet receipt](visual-review/fleet/receipt.json)

**Comparison and limitations.** The three source-disposition hashes and
preserved PDF digests matched their receipts. The archived repeat comparison
reports zero changed pixels between the two *candidate* builds for each
artifact. The current review checked the retained PNG and text hashes using
the two document-baseline tests with Python 3.13 and Pillow 12.2.0. A separate
scratch copy erased the condition on argument slide 8 at rectangle
`(488,84)–(583,103)` of its 693 × 390 px image. This removed 379 nonwhite
pixels and the same test rejected the argument image. The retained expected
images were preserved. [Repeat comparison](visual-review/repeat-comparison.json)

All three receipts report untagged PDFs. The text alternatives help a reader
inspect wording and spatial row order, but page footers, table associations,
figure-to-caption relationships and link order still need testing in a PDF
reader with assistive technology. Word-box heights are geometry measurements,
not nominal font sizes or accessibility thresholds.

All six local tool binaries matched the render-profile hashes. The exact
prepared 489-file TeX cache and candidate PDFs were unavailable to this review,
so it relies on the retained render receipts for the candidate link and font
inventories. The paper notice identifies the Latin Modern package, its authors
and the GUST Font License. The two deck inventories also include Computer
Modern. The package link and hashes do not resolve the notices for the exact
embedded subsets and transitive build inputs. The original source and diagram
reuse dispositions, exact dependency-notice review, owner baseline decision
and publication approval remain open. [Paper notices](SRC-002-NOTICES.md) ·
[Deck disposition](SRC-003-004-review.md)
