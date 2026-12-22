# Paper and deck visual review

These review candidates cover the current editable TeX for the paper, argument
deck and fleet deck. Each document has its own input and output hashes,
page geometry, extracted reading text and contact sheet. The candidate build
preserves the published PDFs and the existing source-disposition maps.

| Source | Pages | Visual reference | Text alternative | Structured HTML draft | Evidence |
| --- | ---: | --- | --- | --- | --- |
| [Research paper](runspindle-paper.tex) | 12 | [Contact sheet](visual-review/paper/contact-sheet.png) | [Reading text](visual-review/paper/text.txt) | [HTML reading copy](accessibility/paper/index.html) | [SRC-002 receipt](visual-review/paper/receipt.json) |
| [Argument deck](argument.tex) | 12 | [Contact sheet](visual-review/argument/contact-sheet.png) | [Reading text](visual-review/argument/text.txt) | [HTML reading copy](accessibility/argument/index.html) | [SRC-003 receipt](visual-review/argument/receipt.json) |
| [Fleet deck](fleet.tex) | 14 | [Contact sheet](visual-review/fleet/contact-sheet.png) | [Reading text](visual-review/fleet/text.txt) | [HTML reading copy](accessibility/fleet/index.html) | [SRC-004 receipt](visual-review/fleet/receipt.json) |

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

The independent build matched every embedded subset name to its pinned full
outline and the upstream archive member. The paper embeds Latin Modern. Both
decks also embed AMSFonts CMR10 version 003.002. The source packages identify
the GUST Font License and SIL Open Font License 1.1 respectively.
[Exact outline and notice evidence](DOCUMENT_VISUAL_NOTICES.md)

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
readable. A later pass below checked the same content in newly compiled, hash-matched PDFs.

| Artifact | Reviewer disposition | Difference from the preserved publication |
| --- | --- | --- |
| SRC-002 paper | **Revise**: add and verify semantic document structure and reading order. | Both versions are US Letter, 612 × 792 pt. A fresh 110 dpi raster of the preserved PDF differs from the candidate on all 12 pages. The synthetic example spans pages 6–7 with different line breaks. |
| SRC-003 argument deck | **Revise**: provide accessible slide/table semantics and verify visible link focus. | The preserved seven-slide, 960 × 540 pt ReportLab export and the candidate's 453.54 × 255.12 pt frames both use 16:9. The TeX version adds structured comparison, cost and reference frames. Align by the source disposition map. |
| SRC-004 fleet deck | **Revise**: provide accessible slide/table semantics and verify visible link focus. | The preserved seven-slide, 960 × 540 pt export becomes 14 frames of 453.54 × 255.12 pt. Slides 5–7 now separate three control questions and slides 13–14 contain references. |

The [artifact-specific review map](SRC-002-004-review-dispositions.json)
binds each disposition to its editable source, source map, receipt, candidate
PDF digest and preserved publication digest. These are reviewer dispositions;
the owner's publication decision remains pending.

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

This mutation only qualifies the argument slide 8 image check. It does not
qualify visual-output mutation detection for the paper or fleet deck. The
repeat comparison proves reproducibility between candidate runs, not parity
with the preserved publications. Existing source and manifest mutation tests
remain distinct from rendered-output checks; the per-artifact limits are
recorded in the [review map](SRC-002-004-review-dispositions.json).

The text alternatives preserve wording and spatial row order. Word-box heights
measure extracted geometry. The native-reader observations below assess
additional navigation behavior.

All six local tool binaries and all 489 prepared cache files matched the
render profile. An independent comparison rebuilt each PDF, extracted text,
page PNG and contact sheet byte for byte. A second complete comparison used
that output, including its PDFs, as the reference. The exact recovery steps,
embedded font mapping and build-dependency notice findings are recorded
separately. [Typesetting inputs and notices](DOCUMENT_VISUAL_NOTICES.md)

**Native PDF reading and zoom.** On macOS, PDFKit extracted text on all
12 paper pages, 12 argument slides and 14 fleet slides. It found 18, 7 and 7
distinct external URI actions respectively, matching the source receipts.
The paper has nine top-level bookmarks. The two decks have none. At twice
the PDF media-box dimensions, paper page 4 showed both figure captions under
their tables and both arrow sequences were legible. Argument slide 8 preserved
the positive-denominator condition and its explicit zero case. Fleet slide 7
preserved the aligned control conditions and the concluding qualification.
PDFKit text extraction retained each inspected fleet label and associated
control on the same line, and the paper's page-top table preceded its caption.
All three PDFs are untagged.

**Accessibility navigation.** A local macOS PDFKit view exposed 12, 12 and
14 page nodes in its accessibility tree. The in-process inspection descended
through each page's accessible children and found static text and link nodes
for all three documents. On argument slide 8, the tree placed the equation,
positive-denominator condition, symbol definitions and zero case in that
order. On fleet slide 7, the title preceded one flattened text element
containing both control-table columns. On paper page 4, the figure captions
appeared after their table text. The view exposed no heading, table, row or
cell roles in the three documents. A screen-reader user would therefore
lack those navigation targets in the inspected tree. The inspection exercised
PDFKit's exposed tree in a private window.

**Independent reviewer disposition (2026-12-08).** After reviewing all three
retained contact sheets and checking the exact source and disposition hashes
against their receipts, I mark the paper, argument deck and fleet deck **revise**
for accessibility. Their visual composition, extracted text, links, and recorded
font notices are suitable as offline visual references. The compiled PDFs are
untagged, and the observed PDFKit trees expose no heading or table navigation
roles; the deck table text is flattened. Those gaps prevent approval as
accessible reading copies. This is a reviewer finding, not the owner's baseline
or publication approval. The exact per-artifact decision and receipt hashes are
in [reviewer-disposition.json](visual-review/reviewer-disposition.json).

The source-bound HTML reading copies below now provide the equivalent headings,
table relationships, equation description and link labels required for the
reading-copy path. The exact reference PDFs remain unchanged. The HTML drafts
still need an actual screen-reader speech and navigation review before the
independent accessibility disposition can change. This decision does not
authorize publication, redistribution of the TeX cache, or a private-source
fidelity claim.

## Source-bound HTML reading copies (draft)

The [HTML build tool](../../tools/build_accessible_reading_copies.py) runs
TeX4ht in SVG mode and binds each output to the hashes of its authored TeX
inputs. The paper links to its section headings and bibliography within the
combined HTML file. Long citations can wrap on narrow screens.
Each deck slide has a heading. Tables expose column and row headers.
The cost equation has a prose description that states the
zero-accepted-outcome case. Link labels are retained.
Empty layout-only rows are removed, and the builder rejects empty table rows or
cells. The [build receipt](accessibility/receipt.json) records each output hash
and keeps build facts separate from assistive-technology review. A limited
manual Orca pass on the previous HTML hashes is recorded in the
[historical screen-reader review](accessibility/screen-reader-review-20261208.json).
It confirms sampled heading order and named-table/header announcements for
those earlier outputs only. The copies were rebuilt after that pass, so those
observations do not transfer to the current hashes. The
[current review status](accessibility/screen-reader-review-status-20261208.json)
records that Orca review of the rebuilt hashes has not run.

These are source-linked reading-copy candidates, not an approval of the PDFs or
publication. TeX4ht output was post-processed because its raw Beamer frame titles
were spans, its table cells were all data cells, and it emitted empty layout
rows. The current copies pass structural checks for headings, links, table
names, header scope, nonempty rows and nonempty cells. They still need
cell-by-cell content review and speech/navigation review on the current hashes,
plus an independent assistive-technology review. The independent reviewer
disposition remains **revise**; these checks do not change the owner's baseline
or publication decisions.

Rebuild from the repository root with TeX Live TeX4ht (`htlatex`) and `dvisvgm`:

```sh
python3 tools/build_accessible_reading_copies.py
```

The build uses `/srv/builds/cargo` for disposable TeX output. Its outputs are
written under `docs/marketing/accessibility/`.

**Keyboard page and link navigation.** A separate check on macOS 27.2
(26B123) loaded each exact candidate into a single-page, auto-scaled PDFKit
view. An inactive application with outbound network access denied delivered
key-down and key-up events to its own hidden 850 × 750 pt AppKit window.
The PDF view was the first responder. Page Down advanced one page at a time
to the last page. Page Up returned through every page in reverse order. One
extra keypress at each boundary kept the current page there.

| Candidate | Observed page sequence | Tab probe page | External link annotations on probe page |
| --- | --- | ---: | ---: |
| Paper | 1–12 and 12–1 | 11 | 19 |
| Argument | 1–12 and 12–1 | 2 | 2 |
| Fleet | 1–14 and 14–1 | 2 | 2 |

On each probe page the reviewer checked the first responder and accessible
link focus before and after Tab, Tab and Shift-Tab. The first responder stayed
on the PDF view, the page number held and zero link nodes reported focus.
The hidden view's bitmap capture showed only the page background, so it
could not resolve a visible focus ring. Page-key navigation was verified in
this mode. Link traversal and visible focus in an active viewer remain
unverified. Interactive VoiceOver speech and rotor behavior were outside the
check.

**Authored text, diagrams and external assets.** The receipt source commit
`e7419bb79684431cc117bec4029e3d55843224c2`, the independently reviewed
composition commit and this draft have identical hashes for each artifact's
authored inputs and disposition file. The paper has six inputs, its root
and five editable diagram tables. Each deck has 12, its root plus 11 TeX
style or frame files. The paper disposition digest is
`f94f360dd605645970c48e778e11d22369be9259ffd4219548e8f644d1968bee`. Both
decks use `442d792ee20b93b990c0e3ecf808ebb26c71dca771ec9122c5222c6ca040b03f`.

| Candidate | Historical material accounted for | What the candidate contains |
| --- | --- | --- |
| Paper | The map accounts for all 28 selected units, including 18 in the recursive paper closure and ten excluded units. | F01–F04 and F07 map to the five editable comparison, triage, effort, workflow and evaluation tables. F05–F06 map to the economics prose and its separate disposition. The original plotted expressions and coordinates were excluded. |
| Argument | Ten original slide instances map to ten labeled frames. | The TeX supplies the text and table cells. Two reference frames bring the total to 12. |
| Fleet | Ten original slide instances map to 12 labeled frames, including three separate identity, observation and control frames. | The TeX supplies the text and table cells. Two reference frames bring the total to 14. |

Each source map records original expression exclusions. The compiled source
closure has no imported illustration or historical PDF. Inspection of the
candidate PDF objects found nine embedded Type 1C subset streams in each
document and zero raster images (including inline images), form XObjects or
file attachments in all three. The paper diagrams are typeset tables with
captions. The decks use the authored style and stock typesetting primitives.
The 23 paper-source and 20 deck-source tests passed. The historical originals
are recorded in the private provenance manifest. This review checked the
public disposition, exact inputs and compiled output. An independent wording
comparison against the private originals was outside this evidence.
[Paper disposition](SRC-002-disposition.json) · [Deck disposition](SRC-003-004-disposition.json) · [Economics disposition](SRC-005-disposition.json)

The candidates implement the recorded exclusions for historical text, diagrams
and binaries. Reusing the original expressions would require a separate rights
decision. The remaining file-level notice questions are identified in the
dependency inventory. Baseline acceptance and publication remain owner decisions.
[Typesetting inputs and notices](DOCUMENT_VISUAL_NOTICES.md)
