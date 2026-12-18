# Synthetic invoice fixtures

These fictional invoice pages exercise an invoice reviewer with a separate purchase-order reference. The development split has eight pages. The independent split has 27 pages across three supplier layouts that do not appear in development. Every page is a flattened 1500 × 1900 PNG. The generator uses no network, personal data, or vendor documents.

## Generate

Use Python 3.10 or later with Pillow and locally installed TrueType fonts. The default is the Windows Fonts directory. On another system, supply a directory containing your licensed copies of these fonts.

| Face | Filenames |
| --- | --- |
| Tahoma and Tahoma Bold (validation set) | `tahoma.ttf`, `tahomabd.ttf` |
| Arial | `arial.ttf`, `arialbd.ttf` |
| Calibri | `calibri.ttf`, `calibrib.ttf` |
| Trebuchet MS | `trebuc.ttf`, `trebucbd.ttf` |
| Consolas | `consola.ttf`, `consolab.ttf` |

```text
python fixtures/generate.py --split dev --out demo-dev
python fixtures/generate.py --split blind --out demo-blind --font-dir C:/Windows/Fonts
```

Choose a new output directory. The script writes `images/`, `orders.csv` and `truth.json`. Generation uses fixed seeds. Matching font files and Pillow builds reproduce the same page pixels. Font files are supplied locally.

## Use for a blind check

Give the extraction program only the PNGs and the order CSV. Keep the answer key and renderer separate until predictions are locked. The CSV contains the authorized quantity and integer unit price in cents per PO and SKU. It has no invoice amounts or totals. Verify extracted fields, multiplication, freight, invoice total and PO keys independently. A PO can confirm an observed value. Missing or visibly modified data require review.

The answer key records each fictional invoice and its underlying printed facts. An empty `reason` marks an eligible page. A reason marks an intentionally held page, including hand-drawn blue pen changes, a cropped amount, covered numeric fields, incorrect arithmetic, a same-total row swap, and a PO price or quantity discrepancy. A masked value in the source remains unknown to the reader. Its underlying value in the private key supports checking the generated fixture.
