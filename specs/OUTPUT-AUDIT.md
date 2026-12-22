# Phase 15 conversion audit

Baseline taken before Phase 16 on the local Docling branch. Private source files and generated evidence stay outside Git. The manually edited EPUB is an editorial comparison, never an input to PDF generation.

| Finding | Evidence | Acceptance check |
|---|---|---|
| Blocking reflow failure | A 309-page print PDF stops at blank page 2. The cover is a full-page image and outlined title art occurs on page 4. | Verify white pages visually before skipping them with a warning. Preserve artwork and avoid treating the cover as a scan. |
| Blocking fixed output size | Default 144 dpi exceeds 48 MB in page PNGs. | Offer explicit lower resolution and keep all existing size gates. Verify page sequence, dimensions and raster digests. |
| Running matter | Alternating author and title headers include changing folios. Chapter openers have standalone folios. | Keep by default. Remove only with explicit review and report affected pages. |
| Structure | Reference has 27 spine items including cover, title, copyright, two introductory sections, four parts and 18 chapters. Headings often use smaller type than body text. | Check structure, order, paragraph joins and emphasized spans independently of EPUBCheck. |
| Reference package | Encryption manifest triggers the existing native EPUB refusal. | Keep that safeguard. Compare readable XHTML only and never modify the original. |

The baseline engine, PDF, legacy Word, repair, IDML and KFX regression selection passed 87 tests. All four synthetic Word designs passed independent spine and navigation checks, browser rendering and EPUBCheck. The synthetic IDML preserve and classic routes passed. The private book is a single comparison case. No claim of universal fidelity or hardware reader compatibility follows.

The additional baseline runs passed all five synthetic PDF profiles. Both eligible English KFX fixtures decoded successfully and the illustrated fixture was correctly excluded. During remediation 28 additional conversions across raw and styled DOC, IDML, native prose PDF, scans, columns and mixed PDF passed EPUBCheck in all four designs.

## Phase 16 local corrections

The authorized PDF now generates Classic, Modern, Elegant and Preserve EPUBs with 27 ordered sections and 27 resolvable navigation targets each. All four and a 309-page 108 dpi fixed copy passed EPUBCheck 5.4.0 with zero messages. Default fixed output remains 144 dpi. The lower resolution is explicit and preserves existing byte limits. Both original file hashes remained unchanged.

Reflow with reviewed margin removal omitted 13 verified white pages and 293 running margins. It retained cover art, cropped outlined title art above native text, 19 closing rules and 11 raised ordinals. The fixed route retained every page. Each reflow edition and the reference had all spine items checked in Chromium at 390 and 768 pixels with no broken images or horizontal overflow. Five fixed pages were sampled. Reference fonts were excluded. Synthetic QA also used EbookLib and the independent KFX decoder.

The diagnostic comparison matched 25 of 27 positions after normalization in each design. The PDF copyright page differs editorially, and another section has a hyphen in place of an em dash. Keep the source text. Four cross-page paragraph breaks and three within-page joins still differ from the edited reference. A heading with a label is one semantic heading. The comparison does not qualify arbitrary books, guarantee matching typography, certify accessibility or replace hardware tests. Review title-art alternatives, human paragraph choices and fixed-page resolution before publication.

## Second reflow comparison

Two private print PDFs with 119 and 309 pages produced 18 and 27 sections respectively. With running matter removal enabled, their Preserve outputs used 11 and 13 style records and just one navigation ID per section. All eight reflow editions passed EPUBCheck 5.4.0 without messages. Chromium rendered all 360 generated section and width combinations at 390 and 768 px without horizontal overflow or broken images. Reference fonts were excluded.

The stricter comparison retains quote and dash distinctions and ignores whitespace, case, Unicode compatibility differences and underscore rules. In each design, 17 of 18 and 26 of 27 sections matched the editorial references. Both copyright pages retain the PDF wording. This check cannot establish identical paragraph boundaries, typography or pagination. The illustrated book also produced a 119-page fixed edition at 144 dpi with zero EPUBCheck messages. The targeted engine, PDF, phases, IDML and KFX suite passed 95 tests.

All 428 fixed page images matched fresh Docling PDF renders pixel for pixel at 144 and 108 dpi respectively. This checks raster consistency within the same renderer. Device scaling and other PDF renderers may differ.

## Preserve typography and imprint follow-up

Both private books were regenerated from the PDFs in four designs with running matter removal. All eight passed EPUBCheck 5.4.0 without messages. All 360 generated section and width combinations at 390 and 768 px had no broken images or horizontal overflow in Chromium. The comparison page loaded 40 previews. Measurements below are for a sampled body paragraph in each opening at 390 px, using local fallback fonts.

| Book by PDF length | Sigil size / line height / bottom margin in px | Preserve in px | Alignment and indent |
|---|---|---|---|
| 119 pages | 16 / 24 / 18.672 | 16 / 24 / 18.672 | Both justified, zero indent |
| 309 pages | 15.328 / 19.9264 / 17.8878 | 15.3333 / 19.9333 / 17.894 | Both justified, zero indent |

The 309-page conversion classified 73 compact paragraphs and two indented paragraphs. The edited reference has 79 compact and two indented paragraphs. Differences in paragraph boundaries, available typefaces and line wrapping remain. The diagnostic text comparison matched 43 of 45 sections per design. Both publication pages preserve print copy, including the suite number and ordering language. Each now groups addresses and contact lines and aligns edition identifiers in a table. The two and three edition rows were checked against the sources. An independent text extractor misordered a letter in the hardback label, so the page image was used to verify the spelling.
The targeted PDF, engine, phases, IDML and KFX regression suite passed 98 tests. Ruff checks passed on the changed engine and test files.

## PDF font embedding comparison

Generated Preserve and Classic again from both PDFs. Each of the four packages passed EPUBCheck 5.4.0 without messages. Classic omitted fonts. The 309-page Preserve book loaded five faces including regular, italic and bold Caslon plus regular and bold Century Schoolbook. Two requested bold italic glyphs were unavailable and the condensed title face had conflicting embedding flags. The 119-page Preserve book loaded six faces including regular and italic Caslon, regular and bold Montserrat, Century Gothic and Oswald Light.

Foliate JS 1.0.1 in Chromium rendered the original editorial EPUBs and generated Preserve books with publication fonts enabled. All 90 generated section and width combinations at 390 and 768 px had no broken images, font load errors or horizontal overflow. This checks one reader environment. No reference font files were used to generate the books.

| PDF length | Body paragraphs paired by text | Same line count at 390 px | Same line count at 768 px |
|---|---|---|---|
| 119 pages | 902 | 832 (92.2%) | 882 (97.8%) |
| 309 pages | 4,061 | 3,830 (94.3%) | 4,003 (98.6%) |

The diagnostic aligns body paragraphs in reading order after removing whitespace and estimates line count from rendered height and line height. It excludes unmatched paragraphs. Equal counts can still have different line endings. The normalized section comparison again matched 43 of 45, with the two previously documented copyright pages retaining PDF wording.
The final targeted regression run passed 104 tests including font fixtures and the PDF job route. Ruff and pip dependency checks passed.
