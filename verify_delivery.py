"""Verify the captured runs and workbook without launching OCR or Excel."""
import argparse
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def check(condition, description):
    if not condition:
        raise ValueError(description)


def inspect_run(prefix, expected):
    raw = (ROOT / "evidence" / (prefix + "-predictions.json")).read_bytes()
    capture = json.loads(raw)
    score = json.loads((ROOT / "evidence" / (prefix + "-score.json")).read_bytes())
    check(hashlib.sha256(raw).hexdigest() == score["prediction_sha256"], prefix + " digest differs")
    for name, sha in capture["source_sha256"].items():
        check(hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == sha, "Reader source changed: " + name)
    fields = ("pages", "eligible", "exact_clears", "exceptions", "safely_held_exceptions", "false_clears")
    check(tuple(score["summary"][field] for field in fields) == expected, prefix + " counts differ")
    pages = capture["pages"]
    names = {page["file"] for page in pages}
    check(len(names) == len(pages) == score["summary"]["pages"], prefix + " source duplication")
    decisions = {item["file"]: item for item in score["records"]}
    check(set(decisions) == names, prefix + " page population differs")
    for page in pages:
        check(page["page"] == 1 and decisions[page["file"]]["status"] == page["status"], "Source page mismatch")
        check(bool(page["issues"]) == (page["status"] == "HOLD"), "Status inconsistent with OCR issues")
    return capture


def cells(book, sheet):
    root = ET.fromstring(book.read(f"xl/worksheets/sheet{sheet}.xml"))
    shared = []
    if "xl/sharedStrings.xml" in book.namelist():
        file = ET.fromstring(book.read("xl/sharedStrings.xml"))
        shared = ["".join(node.text or "" for node in item.iter(NS + "t")) for item in file]
    result = {}
    for cell in root.iter(NS + "c"):
        position = cell.attrib["r"]
        mode = cell.get("t", "n")
        value = cell.findtext(NS + "v")
        check(mode != "e", f"Worksheet error at {sheet}!{position}")
        if mode == "s":
            result[position] = shared[int(value)]
        elif mode == "inlineStr":
            result[position] = "".join(node.text or "" for node in cell.iter(NS + "t"))
        elif mode in ("str", "b"):
            result[position] = value
        elif value is not None:
            result[position] = Decimal(value)
    return result, root


def verify_xlsx(fresh):
    pages = fresh["pages"]
    held = [page for page in pages if page["status"] == "HOLD"]
    with ZipFile(ROOT / "evidence" / "invoice-review.xlsx") as book:
        check(book.testzip() is None, "Bad workbook archive")
        check(not any("externalLink" in name or "vbaProject" in name for name in book.namelist()),
              "Workbook has external links or macros")
        tabs = [item.attrib["name"] for item in ET.fromstring(book.read("xl/workbook.xml")).iter(NS + "sheet")]
        check(tabs == ["Summary", "Invoices", "Line readings", "Review queue"], "Wrong tab order")
        summary, summary_xml = cells(book, 1)
        invoices, _ = cells(book, 2)
        lines, _ = cells(book, 3)
        queue, _ = cells(book, 4)

    line_number = 7
    absent_amounts = 0
    clearance_cents = 0
    for row, page in enumerate(pages, 7):
        check(invoices[f"B{row}"] == page["file"] and invoices[f"C{row}"] == 1, "Invoice source page")
        check(invoices.get(f"D{row}") == page["invoice"] and invoices.get(f"E{row}") == page["po"], "Invoice/PO key")
        check(invoices[f"G{row}"] == page["status"], "Invoice status")
        amount = invoices.get(f"I{row}")
        total_cents = page["total_cents"]
        check(amount is None if total_cents is None else int(round(amount * 100)) == total_cents, "Printed total")
        if page["status"] == "CLEAR":
            clearance_cents += total_cents
        for position, line in enumerate(page["lines"], 1):
            check(lines[f"B{line_number}"] == page["file"] and lines[f"F{line_number}"] == position,
                  "Line source and stable ordinal")
            check(lines.get(f"G{line_number}") == line["sku"], "SKU leading digits")
            stored_amount = lines.get(f"J{line_number}")
            printed_cents = line["amount_cents"]
            check(stored_amount is None if printed_cents is None else int(round(stored_amount * 100)) == printed_cents,
                  "OCR line amount")
            absent_amounts += printed_cents is None
            line_number += 1
    for row, page in enumerate(held, 7):
        check(queue[f"B{row}"] == page["file"] and queue[f"C{row}"] == 1 and queue[f"F{row}"], "Review source or reason")
    check(absent_amounts > 0, "Expected blank amounts inside held lines")
    check([summary[f"C{row}"] for row in range(13, 18)] ==
          [len(pages), len(pages) - len(held), len(held), line_number - 7, Decimal(clearance_cents) / 100],
          "Saved workbook metrics")
    check(all(summary[f"E{row}"] == 0 and summary[f"F{row}"] == "MATCH" for row in range(13, 18)),
          "Built reconciliation mismatch")
    formula_locations = {item.attrib["r"] for item in summary_xml.iter(NS + "c") if item.find(NS + "f") is not None}
    check(all(f"{col}{row}" in formula_locations for row in range(13, 18) for col in "CEF"),
          "Summary reconciliations must retain formulas")
    return {"pages": len(pages), "held": len(held), "line_rows": line_number - 7,
            "blank_line_amounts": absent_amounts, "cleared_cents": clearance_cents}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    inspect_run("v1-blind", (27, 18, 12, 9, 9, 0))
    inspect_run("v2-seen", (27, 18, 18, 9, 9, 0))
    fresh = inspect_run("v2-fresh", (30, 21, 21, 9, 9, 0))
    report = (ROOT / "evidence" / "review-data.js").read_text(encoding="utf-8")
    body = re.fullmatch(r"window\.reviewDesk = (.*);\n", report).group(1)
    data = json.loads(body)
    check({(item["file"], item["status"]) for item in data["documents"]} ==
          {(item["file"], item["status"]) for item in fresh["pages"]}, "Browser queue differs")
    check(data["case"]["amount_cents"] is None, "Case amount inferred")
    print(json.dumps(verify_xlsx(fresh)))


if __name__ == "__main__":
    main()
