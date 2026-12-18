"""Prepare a compact browser and workbook view from sealed results."""
import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image

from extract import read_orders

ISSUES = {
    "blue_ink_near_value": "Blue ink near a value",
    "unreadable_table_cell": "Unclear line field",
    "ocr_disagreement": "OCR reads disagree",
    "line_arithmetic": "Line amount differs from quantity × price",
    "total_arithmetic": "Printed total differs from lines plus freight",
    "po_line_mismatch": "Invoice line differs from PO",
    "unreadable_total_cents": "Printed total unreadable",
    "unreadable_freight_cents": "Freight unreadable",
    "unreadable_invoice": "Invoice ID unreadable",
    "unreadable_date": "Invoice date unreadable",
    "unreadable_po": "PO ID unreadable",
    "unknown_po": "PO ID absent from controls",
    "table_end_unreadable": "Table end unreadable",
    "table_heading_unreadable": "Table heading unreadable",
    "table_row_count": "Unexpected number of rows",
    "potential_duplicate": "Possible duplicate source, invoice or PO",
    "duplicate_sku": "SKU appears more than once",
    "raster_or_engine_error": "Scan or OCR engine failed",
}


def load_run(predictions, scores):
    data = predictions.read_bytes()
    scored = json.loads(scores.read_bytes())
    if scored["prediction_sha256"] != hashlib.sha256(data).hexdigest():
        raise ValueError("Report input differs from sealed prediction")
    return json.loads(data), scored


def benchmark(label, score):
    return {"label": label, **score["summary"], "families": score["families"],
            "eligible_fields": score["eligible_fields"]}


def invoice_records(predictions, score):
    outcome = {item["file"]: item for item in score["records"]}
    records = []
    for page in predictions["pages"]:
        record = {key: page.get(key) for key in
                  ("file", "page", "status", "invoice", "po", "date", "total_cents", "freight_cents", "lines")}
        record["layout"] = outcome[record["file"]]["layout"]
        record["issues"] = [ISSUES[item] for item in page["issues"]]
        records.append(record)
    return records


def hero_case(predictions, original_images, orders, crop_file):
    page = next(page for page in predictions["pages"]
                if page["ink_box"] and page["issues"][0] == "blue_ink_near_value" and
                any(line["amount_cents"] is None and line["sku"] for line in page["lines"]))
    ref = orders.get(page["po"], {})
    number = next(index for index, line in enumerate(page["lines"])
                  if line["amount_cents"] is None and line["sku"] in ref)
    chosen = page["lines"][number]
    price = page["cells"][number]["unit_cents"]["box"]
    ink = page["ink_box"]
    original = original_images / page["file"]
    if hashlib.sha256(original.read_bytes()).hexdigest() != page["sha256"]:
        raise ValueError("Case image does not match source digest")
    with Image.open(original) as picture:
        rotated = picture.convert("RGB").rotate(page["angle"], fillcolor=(255, 255, 255),
                                                resample=Image.Resampling.BICUBIC)
        left, top = max(0, min(price[0], ink[0]) - 62), max(0, ink[1] - 87)
        right, bottom = min(rotated.width, ink[2] + 52), min(rotated.height, ink[3] + 70)
        rotated.crop((left, top, right, bottom)).save(crop_file, optimize=True)
    width, height = right - left, bottom - top
    marker_x, marker_y = max(left, ink[0] - 13), max(top, ink[1] - 11)
    marker_width = min(right, ink[2] + 13) - marker_x
    marker_height = min(bottom, ink[3] + 11) - marker_y
    return {
        "source": page["file"], "page": page["page"], "row": number + 1,
        "invoice": page["invoice"], "po": page["po"], "sku": chosen["sku"],
        "inkRegion": [100 * (marker_x - left) / width, 100 * (marker_y - top) / height,
                      100 * marker_width / width, 100 * marker_height / height],
        "qty": chosen["qty"], "unit_cents": chosen["unit_cents"], "po_qty": ref[chosen["sku"]][0],
        "po_unit_cents": ref[chosen["sku"]][1], "amount_cents": chosen["amount_cents"],
        "reason": ISSUES[page["issues"][0]],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("initial-predictions", "initial-score", "seen-score", "fresh-predictions", "fresh-score",
                 "initial-images", "initial-orders", "evidence", "workbook-input"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    original, initial_score = load_run(args.initial_predictions, args.initial_score)
    fresh, fresh_score = load_run(args.fresh_predictions, args.fresh_score)
    seen_score = json.loads(args.seen_score.read_bytes())
    refs = args.initial_orders.read_bytes()
    if hashlib.sha256(refs).hexdigest() != original["orders_sha256"]:
        raise ValueError("Case PO controls do not match pinned reference")
    data = {
        "runs": [benchmark("Initial blind · V1", initial_score),
                 benchmark("Retest · V2", seen_score),
                 benchmark("New invoices / V2", fresh_score)],
        "documents": invoice_records(fresh, fresh_score),
        "case": hero_case(original, args.initial_images, read_orders(refs), args.evidence / "scan-crop.png"),
    }
    compact = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
    (args.evidence / "review-data.js").write_text("window.reviewDesk = " + compact + ";\n",
                                                 encoding="utf-8", newline="\n")
    args.workbook_input.write_text(compact + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
