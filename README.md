# Invoice review desk

![Invoice OCR checked 30 fictional scans. All 21 eligible invoices cleared and nine exceptions went to review.](evidence/cover.png)

[Open the offline review desk](index.html) · [Download the workbook](evidence/invoice-review.xlsx) · [View the report image](evidence/review-desk.png)

![Invoice review showing a marked amount, review decision and test outcomes](evidence/review-desk.png)

## Buyer summary

I built a local workflow that reads scanned invoices, checks line arithmetic and compares observed quantities and prices against a separate purchase order file. On 30 new fictional pages, it cleared 21 eligible invoices with every scored field correct and held all nine planted exceptions. The queue links each hold to its source page and excludes held invoices from the cleared total.

## Results

| Run | Pages | Exact clears among eligible | Planted exceptions held | False clears |
|---|---:|---:|---:|---:|
| V1 initial blind | 27 | 12 / 18 | 9 / 9 | 0 |
| V2 retest of the original pages | 27 | 18 / 18 | 9 / 9 | 0 |
| V2 new invoices, independently held out | 30 | 21 / 21 | 9 / 9 | 0 |

The first reader sent all six clean Moraine invoices to review. Several printed slashed zeros were misread or disputed. V2 re-reads disputed cells in isolated pixel strips and normalizes qualifying divided-oval glyphs before running OCR again. The first six recovered Moraine pages were from the same set used to investigate the failure. The separate V2 test used newly generated Juniper, Orchard and Wren layouts, with 7/7 exact clears and 3/3 planted exceptions held per layout.

Two unreadable line amounts stayed blank. The workbook retains conflicting readings for review. For example, a damaged total read as $3,997.43 instead of $3,917.43 in `Invoices!I34`. The arithmetic check held that page.

The clearance checks require the expected fields and rows, consistent line and total cents, and matching PO keys, quantities and prices. The independent grade counts a clear as exact only when every observed field and row matches the source key. The scorer counts a wrong field or a planted exception marked clear as a false clear. The workbook includes 30 source pages and 106 line records, with nine pages in the review queue. Clear pages sum to $70,862.16 in the synthetic batch.

### Inspect the runs

| Run | Locked readings | Score by layout and field |
|---|---|---|
| V1 initial blind | [Predictions](evidence/v1-blind-predictions.json) | [Score](evidence/v1-blind-score.json) |
| V2 retest | [Predictions](evidence/v2-seen-predictions.json) | [Score](evidence/v2-seen-score.json) |
| V2 new invoices | [Predictions](evidence/v2-fresh-predictions.json) | [Score](evidence/v2-fresh-score.json) |

The reader received only scan pixels and the separate PO file. In each independent test the source code was fixed and the prediction file was hashed before scoring against the independently authored key. The score files contain those hashes. Requests, device paths and worker logs are outside the sample.

## Five-minute walkthrough

1. Open the review desk. In the source case, compare the boxed ink with the matching quantity of 6 and unit price of $38.23. The line amount is unreadable and remains unfilled.
2. Open **Review queue** and filter **Held pages**. Follow a filename and physical page reference into the workbook’s **Review queue** tab. Check that typed data, source IDs and reasons stay separate.
3. Check **Summary** for the five workbook reconciliations and **Line readings** for the blank uncertain amounts.
4. Run `python -B verify_delivery.py` to verify pinned predictions, source hashes, workbook values, leading-zero IDs and formula caches from the exported files.

## Reproduce

Use Python 3.10 or newer with Pillow and NumPy, installed TrueType fonts listed in [fixtures](fixtures/README.md), and a local Tesseract executable with English data. The captured runs used Windows and Tesseract 5.5. The readers process one 1500 × 1900 PNG at a time with single-threaded OCR. User-supplied scans must match the documented printed field contract for this experiment.

PowerShell from this directory, with three new local fixture directories:

```powershell
python -B -m unittest -v
python -B verify_delivery.py
python -B fixtures/generate.py --split dev --out demo-dev
python -B fixtures/generate.py --split blind --out demo-original
python -B fixtures/validation.py --out demo-new

python -B extract.py --images demo-original/images --orders demo-original/orders.csv --predictions initial.json
python -B extract_v2.py --images demo-original/images --orders demo-original/orders.csv --predictions retest.json
python -B extract_v2.py --images demo-new/images --orders demo-new/orders.csv --predictions final.json
$locked = (Get-FileHash -Algorithm SHA256 -LiteralPath final.json).Hash
python -B score.py --predictions final.json --prediction-sha256 $locked --truth demo-new/truth.json --result final-score.json
```

Add `--tesseract "<local tesseract executable>"` if Tesseract is outside PATH. Outputs must be new files in writable directories on the same filesystem as their temporary export. OCR version, fonts and image libraries can change results or timings. Generate new independently kept fixtures for a future blind claim. Recreating the included cases is a retest.

The saved workbook and offline dashboard are ready to inspect. Rebuilding the workbook requires Node.js and separate access to `@oai/artifact-tool` in the module search path of `build_workbook.mjs`. Recreating the screenshot also requires Playwright and Chromium. These dependencies are not bundled with this repository. Run the following in a working copy.

```powershell
python -B prepare_review.py --initial-predictions evidence/v1-blind-predictions.json --initial-score evidence/v1-blind-score.json --seen-score evidence/v2-seen-score.json --fresh-predictions evidence/v2-fresh-predictions.json --fresh-score evidence/v2-fresh-score.json --initial-images demo-original/images --initial-orders demo-original/orders.csv --evidence evidence --workbook-input review-input.json
node build_workbook.mjs review-input.json evidence/invoice-review.xlsx preview-workbook
node capture.mjs "<local Playwright module>" "<local Chromium executable>" evidence/review-desk.png
```

## Limits

This is a fictional one-page scan contract with fixed field labels, a single currency, separate PO quantities and prices, and two to five typed rows. The controls flag blue markings near printed values, incomplete or contradictory OCR, cents discrepancies and PO mismatches. They cannot recover handwriting, infer masked fields, authenticate invoices, approve payments, or establish performance on arbitrary vendor paperwork. Excel was verified through saved OOXML readback and the workbook engine, with no native Excel session. Browser checks covered offline rendering, keyboard and touch filters on desktop and mobile widths.
