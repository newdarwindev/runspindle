# Typesetting input and notice review

The three independently rebuilt PDFs match the candidate SHA-256 values in their
receipts. All 481 bundle members, the bundle index, six cache metadata files
and the serialized LaTeX format match the 489 entries in the native render
profile. Each of two successive executions of the repository's strict
`--compare` command reproduced every PDF, page PNG, contact sheet and text file.
The second comparison used the first output, including its PDFs.
[Render profile](document-visual-toolchain.json) · [Build and review](DOCUMENT_VISUAL_REVIEW.md)

## Fonts in the PDF candidates

Each name below is the suffix after the PDF subset tag. For each occurrence,
the review matched the name from the candidate's `pdffonts` output to the
PostScript `/FontName` in a pinned Type 1 input, then compared the entire
input byte for byte with the corresponding CTAN archive entry. The digest
identifies the full input outline. The receipt identifies each embedded subset
and the digest of its containing PDF.

| PDF font name | Full outline | Candidate | Outline SHA-256 |
| --- | --- | --- | --- |
| CMR10 | `cmr10.pfb` | argument, fleet | `fdcede8794018df5f2b58f0905fb20a2b418ed8f67b73ee12445855dfbe5b1be` |
| LMMathItalic10-Regular | `lmmi10.pfb` | paper, argument, fleet | `c24662506b402f3e0033cc75eb746eb490a1b7477e6b3ef52053f5025ec0fc57` |
| LMMathSymbols10-Regular | `lmsy10.pfb` | paper, argument, fleet | `9969fd5ae5281ad40cdf6d8caf50084636a43ed7b7647e0e9e1195e859cec7cc` |
| LMMono10-Regular | `lmtt10.pfb` | paper | `4b266a3e09581283d72e31df9f240811c77e02f8debf720744cc4614f7493616` |
| LMRoman10-Bold | `lmbx10.pfb` | paper | `4acd67f9ece59a12e073aa863dbb1d5cea194f7f7b88ecce4659184d8275aa42` |
| LMRoman10-Italic | `lmri10.pfb` | paper | `1239c71330ac8f0584e22f4d6abd0f016421fc73c545b15512ccf80b263f5c66` |
| LMRoman10-Regular | `lmr10.pfb` | paper | `84eb01245abb17c0530ca3909427256d73df8bed2d7243b9f2717ca08c010ac8` |
| LMRoman12-Bold | `lmbx12.pfb` | paper | `fb9b7cf1d13a8a837c2c6b238e7255f8d6f4cd6608bf3024ee68e43d04f01a08` |
| LMRoman12-Regular | `lmr12.pfb` | paper | `d5fd4fdecfdbc8f97e955964aa2574927182303df178fe0c2e568fe9056e326c` |
| LMRoman17-Regular | `lmr17.pfb` | paper | `03b0f1f3e62a2866480f8f12edd465349a8f18afac0d5fb906dd493254d950fb` |
| LMSans10-Bold | `lmssbx10.pfb` | argument, fleet | `bc7ab0fde2bc8a670051171fdb47d2b361fa5048011d179868ef2495458029e3` |
| LMSans10-Oblique | `lmsso10.pfb` | argument, fleet | `8daca5001d969511edd3e5f4ed7900f689b2aaa83481248541596b6912ff21c8` |
| LMSans10-Regular | `lmss10.pfb` | argument, fleet | `55a4ebed5e5a9e9b8ffdee75ff27fd4c19bb65deec6de72fd23990b1e40c91ab` |
| LMSans8-Regular | `lmss8.pfb` | argument, fleet | `48f972b0c6b2d320c5590da1c549dccf6751ba039d2d114e0134a2684539d6c0` |
| LMSans9-Oblique | `lmsso9.pfb` | argument, fleet | `4caba829c1fdb557ed13dc0c9c537066c52009cfe43ccf701a7e6431e3e7edf3` |
| LMSans9-Regular | `lmss9.pfb` | argument, fleet | `bca189a80c34eeb4bd22c6f2457eaaa977618e32cc641b0a64a064cefc4588ec` |

The paper uses nine Latin Modern fonts. Each deck uses eight Latin Modern fonts
and CMR10. The three PDFs use 16 distinct outlines. All 22
Latin Modern Type 1 files in the cache matched the archive members under
`lm/fonts/type1/public/lm/`. The remaining cache outline matches
`amsfonts/pfb/cmr10.pfb`. Both archives list the observed filenames in their
manifests. [Latin Modern archive](https://mirrors.ctan.org/fonts/lm.zip) · [AMSFonts archive](https://mirrors.ctan.org/fonts/amsfonts.zip)

Latin Modern 2.005 credits Bogusław Jackowski and Janusz M. Nowacki on behalf of
TeX Users Groups, copyright 2003–2021. Its GUST Font License 1.0 names LPPL
1.3c or later. CMR10 version 003.002 credits the American Mathematical Society,
copyright 1997 and 2009. Its outline identifies the reserved name CMR10 and
SIL Open Font License 1.1. The AMSFonts README also describes the separately
licensed Type 1 fonts. [Latin Modern README and notices](https://ctan.org/tex-archive/fonts/lm/doc/fonts/lm) · [AMSFonts notices](https://ctan.org/tex-archive/fonts/amsfonts/doc)

| Upstream archive member | Notice or manifest SHA-256 |
| --- | --- |
| `lm/doc/fonts/lm/README-Latin-Modern.TXT` | `7cac4a4a78985ccb1ed429bb2eddf32eeb2e413c94493c7b268385bb7b525250` |
| `lm/doc/fonts/lm/GUST-FONT-LICENSE.TXT` | `49ea6cb9257bbee0a3979c48a774cd221550ac1c20c95549efe45fc99cc18050` |
| `lm/doc/fonts/lm/MANIFEST-Latin-Modern.TXT` | `402c79f4ede8548a6fe6f82f42f0288cb0243ba2403dfdeeaadf55d189a46fae` |
| `amsfonts/README` | `2e2ced3494d3e5f04345804b85c1acb67c23bdd742f3e71f8772f768a59ed451` |
| `amsfonts/doc/OFL.txt` | `aa783fdd47e92743bafe79277ac4067d20339344dc5b64a09c2d0f869b2999dc` |
| `amsfonts/manifest.txt` | `9ba2c1559deca3c566646a6260ffb950fe43d26ea55412da6f42e744a211a6b3` |

## Build dependencies

The exact cached headers identify the following representative inputs. The
profile gives each input's path and digest. These findings describe the TeX
build dependencies separately from the outlines embedded in the candidates.

| Pinned input | Evidence in the input or identified upstream version |
| --- | --- |
| `article.cls`, `geometry.sty`, `iftex.sty` | Headers identify LPPL 1.3c or later. |
| `hyperref.sty` | Generated package header identifies LPPL 1.3 or later. |
| `beamer.cls` 3.71 | The versioned package notice lists GPL 2 or later and LPPL 1.3c or later for the code. [Beamer 3.71 notice](https://github.com/josephwright/beamer/blob/v3.71/LICENSE.md) |
| `pgfcore.code.tex`, `pgf.revision.tex` 3.1.10 | The versioned package notice lists GPL 2 and LPPL 1.3c for the code. [PGF 3.1.10 notice](https://github.com/pgf-tikz/pgf/blob/3.1.10/doc/generic/pgf/licenses/LICENSE) |
| `glyphlist.txt` | The pinned Adobe Glyph List header credits Adobe Systems Incorporated (2002, 2010, 2015) and names Apache License 2.0. |
| `CaseFolding.txt`, `GraphemeBreakProperty.txt`, `SpecialCasing.txt`, `UnicodeData.txt` | All four byte-match the Unicode Character Database 15.1.0 archive. Its dated README credits Unicode, Inc. and points to its terms of use. [Unicode 15.1.0 archive](https://www.unicode.org/Public/zipped/15.1.0/UCD.zip) |

The cached `hyph-utf8/patterns/tex/` directory contains 80 pattern files.
Their own structured headers name MIT (33), LPPL (26), GPL (4), LGPL (2),
MPL (1), MIT/X11 (1) and BSD 3-clause (1). Twelve have no named license in
that header field. For example, the American English file contains a
notice-preservation condition in prose. The French and reformed German files
identify MIT. These counts index the files' labels. Versions, alternatives
and individual conditions remain in the files.

## Complete dependency trace

The input inventory accounts for every member used to prepare the pinned
cache. It distinguishes an exact upstream byte match from the evidence for a
particular file's terms. The `notice_evidence` column locates the statement
in a pinned file, names the upstream package notice, or marks the individual
terms unresolved. Package catalogue labels come directly from the historical
TeX Live database. Some packages contain files with different terms.
[481-file notice inventory](visual-dependency-notices.tsv)

| Members | Independent byte comparison |
| ---: | --- |
| 472 | Matched individual files in 111 archives from the final TeX Live 2023 repository. Each downloaded archive matched the size and SHA-512 in its historical package database. Its compressed database SHA-256 is `c3ed3818114393f3ff5ef5bb4fd3e8b460f49d0b2532457d72875c6b6bab34ae`. [Package database](https://ftp.math.utah.edu/pub/tex/historic/systems/texlive/2023/tlnet-final/tlpkg/texlive.tlpdb.xz) · [Package archives](https://ftp.math.utah.edu/pub/tex/historic/systems/texlive/2023/tlnet-final/archive/) |
| 4 | The two German pattern files and their two wrappers match `dehyph-exptl` revision 70233 from the March 16 repository. Both pattern headers identify MIT. The wrappers carry Werner Lemberg's express use, modification and distribution notice. [Historical package](https://texlive.info/tlnet-archive/2024/03/16/tlnet/archive/dehyph-exptl.tar.xz) |
| 3 | The installed `kanjix.map`, `pdftex.map` and `language.dat` match members of the March 12 TeX Live 2024 distribution. The review decoded XZ blocks 167, 169 and 303 by byte range and compared the individual tar members. The maps identify updmap as generator. The language file identifies tlmgr and labels the `language.us` preamble public domain. Its table refers to separately sourced language patterns. [TeX Live 2024 release tree](https://ftp.math.utah.edu/pub/tex/historic/systems/texlive/2024/texlive-20240312-texmf.tar.xz) |
| 1 | The archived LaTeX kernel plus the matching Tectonic missing-file error patch produces the exact pinned `latex.ltx`. [Upstream patch](https://github.com/tectonic-typesetting/tectonic-texlive-bundles/blob/4b111c1f32492ca36d8656b670d3acab8d4bc066/bundles/texlive2023/patches/texlive/latex.ltx.diff) |
| 1 | The one-line format entry point byte-matches Tectonic's published wrapper. The upstream repository retains its MIT notice. [Format wrapper](https://github.com/tectonic-typesetting/tectonic-texlive-bundles/blob/4b111c1f32492ca36d8656b670d3acab8d4bc066/bundles/texlive2023/include/tectonic/tectonic-format-latex.tex) · [Repository notice](https://github.com/tectonic-typesetting/tectonic-texlive-bundles/blob/4b111c1f32492ca36d8656b670d3acab8d4bc066/LICENSE) |

All 76 Latin Modern inputs, including the metrics, outlines, encodings and
LaTeX definitions, match CTAN archive members. All 39 Beamer input names
appear in its code manifest, including the cached bibliography icon PDFs.
For PGF, 51 of 52 files also match individual code blobs in the upstream
3.1.10 tag. The remaining `pgf.revision.tex` sets the version and date.
[Beamer code manifest](https://github.com/josephwright/beamer/blob/v3.71/doc/licenses/manifest-code.txt) · [PGF 3.1.10 code and documentation terms](https://github.com/pgf-tikz/pgf/blob/3.1.10/doc/generic/pgf/licenses/LICENSE)

The inventory explicitly marks 56 inputs with unresolved individual or
component terms.
Examples include compiled TeX metrics, generated quote-pattern supplements
without notice headers, two supplemental glyph lists and the component
mappings in the generated updmap tables. The header line numbers are pointers
for review. Some point to separate license texts or terms in another source
file. The inventory describes the preparation cache, which includes inputs
beyond the font subsets embedded in the PDFs. Any decision to redistribute a
complete cache would require reviewing that broader set.

## Reconstructing the historical cache

The pinned bundle URL, the SHA-256 of each required file and its destination
relative to a clean cache home are in the render profile. The observed cache
can be reconstructed outside the repository.

1. Read the first 128 bytes of the pinned `.ttb`. Its little-endian index
   offset and compressed and uncompressed lengths at byte 18 are 1786365947,
   7651503 and 22219024. Fetch just that range and decompress gzip. The raw
   index digest is `528c996790000ddd1bb5e3b8e263852a9d71c6f84e50d1916bb16a21ac7043d2`.
2. Match each of the 481 required members to its complete path and digest in
   the index's `[FILELIST]`. Fetch its absolute byte range, decompress gzip,
   and check length and SHA-256 before placing it in the private cache copy.
3. Both `.ttb` pointer files contain the bundle ID
   `8fae742a1d9453fc3abfe7c6971363696f611ade1266c17788ccb5c18ffd1312`
   plus a newline. The historical `.tar` pointer is the previous public
   bundle's `SHA256SUM` plus a newline. Its 64 data bytes start at offset
   2881560576. The three cache `.lock` files contain ASCII Unix seconds
   without a newline, direct host `1795210640`, CDN host `1795210524` and
   previous bundle `1795210507`. These are the original hash-matched
   timestamps. [Previous bundle](https://data1.fullyjustified.net/tlextras-2022.0r0.tar)
4. In a disposable copy of that cache, the pinned Tectonic 0.17 in cached,
   untrusted mode generated the LaTeX format with the pinned source-date
   epoch, locale and timezone. Keep the network disabled while generating
   the format and allow scratch writes for `formats/` and compiler output.
   Copy the generated format only after its SHA-256 matches
   `bb190bf834dca9679db63b324f95cdf51e6a62dfd64902c0bebe582612df66db`.
5. Run the repository's normal comparison using the reconstructed cache.
   Its strict check requires the entire 489-entry manifest before compiling.
   Keep local output outside the repository. Remove the cache and generated
   candidates after review when they are no longer needed.

Owner review covers any redistribution of the cache, font packages, PDFs or
source material.
