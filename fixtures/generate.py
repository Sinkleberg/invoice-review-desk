"""Create original fictional invoice PNGs and independent reference controls."""

import argparse
import csv
import hashlib
import json
import os
import random
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont


SIZE = (1500, 1900)
ROOT_SEEDS = {"dev": 2026121807, "blind": 2026121817}
BLACK = (19, 23, 26)
BLUE_INK = (25, 69, 173)


@dataclass(frozen=True)
class Layout:
    brand: str
    font: str
    bold: str
    meta: tuple[int, int]
    meta_labels: tuple[str, ...]
    columns: tuple[int, int, int, int]
    heading_y: int
    total_at: tuple[int, int]
    row_gap: int
    right_numbers: bool = False


LAYOUTS = {
    "cinder": Layout("Cinder Ridge Supplies", "arial.ttf", "arialbd.ttf", (120, 265), ("Invoice", "Date", "PO"),
                     (123, 460, 760, 1100), 589, (912, 1413), 112),
    "redbud": Layout("Redbud Fixture Co.", "calibri.ttf", "calibrib.ttf", (810, 250), ("Date", "PO", "Invoice"),
                     (170, 465, 817, 1140), 520, (166, 1420), 120),
    "hawthorn": Layout("Hawthorn Trail Parts", "calibri.ttf", "calibrib.ttf", (913, 180), ("PO", "Date", "Invoice"),
                       (133, 493, 798, 1115), 565, (905, 1436), 118),
    "violet": Layout("Violet Kiln Materials", "trebuc.ttf", "trebucbd.ttf", (500, 275), ("Date", "Invoice", "PO"),
                     (129, 545, 920, 1318), 676, (135, 1505), 110, True),
    "moraine": Layout("Moraine Fixture Bureau", "consola.ttf", "consolab.ttf", (119, 214), ("Invoice", "PO", "Date"),
                      (161, 453, 804, 1152), 513, (975, 1420), 121),
}

# Each entry names layout, printed row count, treatment and scan handling.
DEV = (
    ("cinder", 3, "clear", False), ("cinder", 4, "clear", True),
    ("redbud", 2, "credit", False), ("redbud", 5, "clear", True),
    ("cinder", 3, "handwritten_over", False), ("redbud", 4, "cropped_amount", True),
    ("cinder", 2, "wrong_arithmetic", False), ("redbud", 3, "po_price", False),
)
BLIND = (
    ("hawthorn", 2, "clear", False), ("hawthorn", 3, "clear", True), ("hawthorn", 5, "clear", False),
    ("hawthorn", 4, "credit", True), ("hawthorn", 5, "clear", True), ("hawthorn", 3, "clear", False),
    ("hawthorn", 3, "handwritten_over", True), ("hawthorn", 4, "cropped_amount", False), ("hawthorn", 5, "po_qty", True),
    ("violet", 3, "clear", True), ("violet", 2, "clear", False), ("violet", 5, "credit", False),
    ("violet", 4, "clear", False), ("violet", 5, "clear", True), ("violet", 3, "clear", True),
    ("violet", 4, "handwritten_beside", False), ("violet", 2, "same_total_swap", True), ("violet", 4, "damaged_total", False),
    ("moraine", 4, "clear", False), ("moraine", 5, "clear", True), ("moraine", 2, "clear", False),
    ("moraine", 3, "credit", False), ("moraine", 4, "clear", True), ("moraine", 5, "clear", True),
    ("moraine", 3, "wrong_arithmetic", True), ("moraine", 3, "po_price", False), ("moraine", 4, "damaged_sku", True),
)


def money(cents):
    prefix = "-" if cents < 0 else ""
    units, fraction = divmod(abs(cents), 100)
    return f"{prefix}{units}.{fraction:02d}"


def original_facts(split):
    rng = random.Random(ROOT_SEEDS[split])
    assignments = DEV if split == "dev" else BLIND
    start = 1300 if split == "dev" else 3300
    invoices = iter(rng.sample(range(start, start + 900), len(assignments)))
    purchase_orders = iter(rng.sample(range(start + 1000, start + 1900), len(assignments)))
    sku_pool = iter(rng.sample(range(1050 if split == "dev" else 4800, 3450 if split == "dev" else 8200), 5 * len(assignments)))
    pages, po_rows = [], []
    for index, (layout, row_count, treatment, scanned) in enumerate(assignments):
        file_id = hashlib.sha256(f"precision/v1/{split}/{rng.getrandbits(64)}".encode()).hexdigest()[:16] + ".png"
        po = f"{next(purchase_orders):06d}"
        invoice_id = f"{next(invoices):06d}"
        month = (7 if index % 2 else 8) if split == "dev" else (10 if index % 2 else 11)
        lines = []
        for row in range(row_count):
            sku = f"{next(sku_pool):05d}"
            qty = rng.randint(1, 12)
            if treatment == "credit":
                qty = -qty
            unit = rng.randint(425, 15695)
            lines.append(dict(sku=sku, qty=qty, unit_cents=unit, amount_cents=qty * unit))
            changed_price = treatment == "po_price" and row == 0
            changed_qty = treatment == "po_qty" and row == row_count - 1
            po_rows.append({"po": po, "sku": sku, "qty": qty + changed_qty, "unit_cents": unit + (170 if changed_price else 0)})
        if treatment == "same_total_swap":
            first, second = lines[:2]
            assert first["amount_cents"] != second["amount_cents"]
            first["amount_cents"], second["amount_cents"] = second["amount_cents"], first["amount_cents"]
        elif treatment == "wrong_arithmetic":
            lines[1]["amount_cents"] += 713
        freight = rng.choice((0, 0, 450, 825, 1390)) if treatment != "credit" else 0
        truth = {
            "file": file_id, "layout": layout, "invoice": invoice_id, "date": f"2026-{month:02d}-{rng.randint(1, 26):02d}",
            "po": po, "lines": lines, "freight_cents": freight, "total_cents": sum(line["amount_cents"] for line in lines) + freight,
            "reason": "" if treatment in {"clear", "credit"} else treatment,
        }
        pages.append((truth, scanned, rng.getrandbits(64)))
    return pages, sorted(po_rows, key=lambda row: (row["po"], row["sku"]))


def page_frame(draw, design, color, regular, bold):
    if design.brand.startswith("Cinder"):
        draw.text((112, 105), design.brand, font=bold, fill=color, anchor="lt")
        draw.line((110, 180, 1390, 180), fill=color, width=4)
    elif design.brand.startswith("Redbud"):
        draw.rounded_rectangle((109, 111, 655, 213), radius=23, outline=color, width=4)
        draw.text((145, 141), design.brand, font=bold, fill=color, anchor="lt")
    elif design.brand.startswith("Hawthorn"):
        draw.line((152, 120, 152, 255), fill=color, width=7)
        draw.text((188, 141), design.brand, font=bold, fill=color, anchor="lt")
        draw.text((188, 204), "Trade supplies", font=regular, fill=color, anchor="lt")
    elif design.brand.startswith("Violet"):
        draw.text((750, 118), design.brand, font=bold, fill=color, anchor="mt")
        draw.line((350, 194, 1150, 194), fill=color, width=4)
        draw.line((118, 1452, 728, 1452), fill=color, width=4)
    else:
        draw.text((820, 91), design.brand, font=bold, fill=color, anchor="lt")
        draw.line((117, 415, 1390, 415), fill=color, width=4)
        draw.line((961, 1374, 1390, 1374), fill=color, width=3)


def correction(draw, box, over):
    x0, top, x1, bottom = box
    middle = (top + bottom) // 2
    if over:
        draw.line([(x0 - 12, middle + 7), (x0 + 10, middle - 3), (x1 - 8, middle + 3), (x1 + 14, middle - 10)],
                  width=5, fill=BLUE_INK, joint="curve")
        draw.line([(x0 - 8, middle + 14), (x0 + 12, middle + 8), (x1 + 7, middle + 2)], width=3, fill=BLUE_INK, joint="curve")
        x = x1 + 28
    else:
        x = x0 - 78
        draw.line([(x + 42, middle + 11), (x0 - 6, middle + 7), (x0 + 2, middle + 1)], width=4, fill=BLUE_INK)
    # Two irregular handwritten numeral strokes in pen. They are never typeset or treated as replacements.
    y = top - 1
    draw.line([(x + 14, y + 2), (x + 4, y + 25), (x + 25, y + 22), (x + 26, y + 4), (x + 24, y + 38)],
              width=4, fill=BLUE_INK, joint="curve")
    draw.line([(x + 34, y + 5), (x + 49, y + 1), (x + 57, y + 5), (x + 46, y + 20), (x + 41, y + 38)],
              width=4, fill=BLUE_INK, joint="curve")


def damage(draw, box, paper, treatment, digit_width=0):
    x0, y0, x1, y1 = box
    if treatment == "cropped_amount":
        draw.rectangle((x1 - digit_width, y0 - 2, x1 + 5, y1 + 5), fill=paper)
    else:
        gray = (154, 157, 156) if treatment == "damaged_total" else (170, 171, 169)
        center = (x0 + x1) // 2
        draw.polygon([(center - 16, y0 - 4), (center + 18, y0 + 2), (center + 15, y1 + 5), (center - 11, y1 - 2)], fill=gray)


def load_fonts(directory, design):
    sizes = (44, 39, 48, 29)
    names = (design.font, design.bold, design.bold, design.font)
    loaded = [ImageFont.truetype(str(directory / name), size) for name, size in zip(names, sizes)]
    assert min(loaded[0].getbbox(digit)[3] - loaded[0].getbbox(digit)[1] for digit in "0123456789") >= 24
    return loaded


def render(truth, scanned, seed, fonts):
    design = LAYOUTS[truth["layout"]]
    body, headers, brand, sublabel = fonts
    paper = (252, 252, 252) if scanned else (255, 255, 255)
    image = Image.new("RGB", SIZE, paper)
    draw = ImageDraw.Draw(image)
    color = (62, 68, 72)
    page_frame(draw, design, color, sublabel, brand)
    for index, field in enumerate(design.meta_labels):
        draw.text((design.meta[0], design.meta[1] + 72 * index), f"{field}: {truth[field.lower()]}",
                  font=body, fill=BLACK, anchor="lt")
    for index, (x, heading) in enumerate(zip(design.columns, ("SKU", "Qty", "Price", "Amount"))):
        anchor = "rt" if design.right_numbers and index else "lt"
        draw.text((x, design.heading_y), heading, font=headers, fill=BLACK, anchor=anchor)
    draw.line((111, design.heading_y + 56, 1388, design.heading_y + 56), fill=color, width=4)
    for row, line in enumerate(truth["lines"]):
        y = design.heading_y + 108 + row * design.row_gap
        values = line["sku"], str(line["qty"]), money(line["unit_cents"]), money(line["amount_cents"])
        for index, (x, value) in enumerate(zip(design.columns, values)):
            anchor = "rt" if design.right_numbers and index else "lt"
            draw.text((x, y), value, font=body, fill=BLACK, anchor=anchor)
            if row == 1:
                box = draw.textbbox((x, y), value, font=body, anchor=anchor)
                reason = truth["reason"]
                if (reason, index) in {("handwritten_over", 3), ("handwritten_beside", 2)}:
                    correction(draw, box, over=reason == "handwritten_over")
                if (reason, index) in {("cropped_amount", 3), ("damaged_sku", 0)}:
                    width = round(draw.textlength(value[-1], font=body)) if reason == "cropped_amount" else 0
                    damage(draw, box, paper, reason, width)
    for offset, field in enumerate(("Freight", "Total")):
        x, y = design.total_at[0], design.total_at[1] + offset * 77
        heading = field + ": "
        value = money(truth[field.lower() + "_cents"])
        draw.text((x, y), heading + value, font=body, fill=BLACK, anchor="lt")
        if field == "Total" and truth["reason"] == "damaged_total":
            value_start = x + round(draw.textlength(heading, font=body))
            damage(draw, draw.textbbox((value_start, y), value, font=body, anchor="lt"), paper, "damaged_total")
    if scanned:
        rng = random.Random(seed)
        angle = rng.choice((-0.83, -0.58, 0.41, 0.74))
        image = image.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=paper).filter(ImageFilter.GaussianBlur(0.24))
        pixels = image.load()
        for _ in range(19000):
            x, y = rng.randrange(SIZE[0]), rng.randrange(SIZE[1])
            shift = rng.randint(1, 24)
            pixels[x, y] = tuple(max(0, value - shift) for value in pixels[x, y])
    return image if truth["reason"].startswith("handwritten") else image.convert("L")


def generate(output, split, font_directory, page_guard=None):
    pages, reference = original_facts(split)
    fonts = {name: load_fonts(font_directory, LAYOUTS[name]) for name in {page[0]["layout"] for page in pages}}
    output.mkdir(parents=True)
    images = output / "images"
    images.mkdir()
    # Author the answer key independently before the renderer runs.
    truth = sorted((page[0] for page in pages), key=lambda page: page["file"])
    (output / "truth.json").write_text(json.dumps(truth, indent=2) + "\n", encoding="utf-8")
    with (output / "orders.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=("po", "sku", "qty", "unit_cents"), lineterminator="\n")
        writer.writeheader()
        writer.writerows(reference)
    for page, scanned, seed in pages:
        if page_guard:
            page_guard()
        with render(page, scanned, seed, fonts[page["layout"]]) as image:
            image.save(images / page["file"], format="PNG", compress_level=5)
    if page_guard:
        page_guard()
    return len(truth)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--split", required=True, choices=ROOT_SEEDS)
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    parser.add_argument("--font-dir", type=Path, default=windir / "Fonts")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("choose a new output directory")
    count = generate(args.out, args.split, args.font_dir)
    print(f"Wrote {count} synthetic {args.split} pages.")


if __name__ == "__main__":
    main()
