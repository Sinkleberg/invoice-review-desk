"""Generate B07's second independent validation set, using Pillow and local fonts."""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from generate import BLACK, SIZE, money


THEMES = {
    "juniper": (
        "Juniper Retail Components", "arial.ttf", "arialbd.ttf",
        (("PO", 117, 246), ("Invoice", 117, 316), ("Date", 117, 386)),
        (151, 572, 934, 1337), 542, 113, (919, 1468), True,
    ),
    "orchard": (
        "Orchard Industrial Stock", "consola.ttf", "consolab.ttf",
        (("Date", 815, 232), ("PO", 815, 302), ("Invoice", 815, 372)),
        (193, 523, 846, 1168), 636, 111, (451, 1482), False,
    ),
    "wren": (
        "Wren Works Tools", "tahoma.ttf", "tahomabd.ttf",
        (("Invoice", 141, 245), ("Date", 754, 315), ("PO", 141, 385)),
        (144, 579, 930, 1273), 589, 115, (150, 1504), True,
    ),
}

# The first seven entries per family are eligible. Numeric decisions come from the printed page
# plus independent PO controls. The three deliberate exceptions exercise distinct ways to hold it.
CASES = {
    "juniper": (
        (4, "", False, False), (2, "", True, False), (5, "", True, False), (3, "", False, True),
        (4, "", True, False), (2, "", False, False), (5, "", False, False),
        (3, "handwritten_over", True, False), (4, "cropped_amount", False, False), (3, "wrong_total", True, False),
    ),
    "orchard": (
        (2, "", True, False), (4, "", False, False), (5, "", True, False), (2, "", False, True),
        (3, "", False, False), (5, "", True, False), (4, "", False, False),
        (4, "handwritten_beside", False, False), (2, "damaged_total", True, False), (5, "same_total_swap", False, False),
    ),
    "wren": (
        (5, "", False, False), (4, "", True, False), (3, "", False, False), (2, "", True, True),
        (5, "", True, False), (3, "", False, False), (4, "", True, False),
        (3, "handwritten_over", False, False), (4, "damaged_sku", True, False), (2, "wrong_total_and_po_price", False, True),
    ),
}


def create_facts():
    rng = random.Random(20261218190419)
    codes = iter(rng.sample(range(6970, 7510), 30))
    refs = iter(rng.sample(range(7780, 8510), 30))
    products = iter(rng.sample(range(3500, 4750), 130))
    pages, orders = [], []
    for family, cases in CASES.items():
        for index, (row_count, reason, scanned, credit) in enumerate(cases):
            name = hashlib.sha256(f"coastal-aperture/retest/{rng.getrandbits(96)}".encode()).hexdigest()[:16] + ".png"
            po = f"{next(refs):06d}"
            lines = []
            for row in range(row_count):
                quantity = rng.randint(1, 15)
                if credit:
                    quantity = -quantity
                price = rng.randint(399, 24535)
                sku = f"{next(products):05d}"
                ordered = price - 235 if reason == "wrong_total_and_po_price" and row == 0 else price
                orders.append(dict(po=po, sku=sku, qty=quantity, unit_cents=ordered))
                lines.append(dict(sku=sku, qty=quantity, unit_cents=price, amount_cents=quantity * price))
            if reason == "same_total_swap":
                first, last = lines[0], lines[-1]
                assert first["amount_cents"] != last["amount_cents"]
                first["amount_cents"], last["amount_cents"] = last["amount_cents"], first["amount_cents"]
            freight = 0 if credit else rng.choice((0, 0, 595, 870, 1575))
            printed_total_adjustment = 525 if reason == "wrong_total" else -1079 if reason == "wrong_total_and_po_price" else 0
            data = {
                "file": name, "layout": family, "invoice": f"{next(codes):06d}",
                "date": f"2026-{5 + index % 2:02d}-{rng.randint(1, 27):02d}", "po": po, "lines": lines,
                "freight_cents": freight, "total_cents": sum(item["amount_cents"] for item in lines) + freight + printed_total_adjustment,
                "reason": reason,
            }
            pages.append((data, scanned, rng.getrandbits(80)))
    return pages, sorted(orders, key=lambda row: (row["po"], row["sku"]))


def colors_and_borders(draw, family, brand, name_font):
    slate = (51, 57, 60)
    if family == "juniper":
        draw.line((105, 108, 1395, 108), fill=slate, width=5)
        draw.text((1381, 137), brand, font=name_font, anchor="rt", fill=slate)
        draw.rounded_rectangle((892, 1425, 1391, 1645), radius=16, outline=(212, 216, 217), width=5)
    elif family == "orchard":
        draw.rounded_rectangle((124, 119, 793, 208), radius=14, fill=(230, 232, 232))
        draw.text((153, 141), brand, font=name_font, anchor="lt", fill=slate)
        draw.line((142, 527, 1360, 527), fill=slate, width=4)
        draw.line((426, 1445, 1012, 1445), fill=slate, width=4)
    else:
        draw.text((750, 106), brand, font=name_font, anchor="mt", fill=slate)
        draw.line((298, 182, 1202, 182), fill=slate, width=5)
        draw.line((135, 1465, 677, 1465), fill=slate, width=5)


def written_control(draw, bbox, overlapping, style):
    x0, y0, x1, y1 = bbox
    y = (y0 + y1) // 2
    pen = (26, 64, 161) if style == "wren" else (18, 77, 156)
    if overlapping:
        draw.line([(x0 - 9, y + 8), (x0 + 24, y - 2), (x1 - 7, y + 3), (x1 + 13, y - 5)],
                  fill=pen, width=5, joint="curve")
        # Keep pen strokes beside the struck-through print across both column alignments.
        x = x1 + 26 if style == "juniper" else x0 - 63
    else:
        x = x1 + 24
        draw.line([(x + 3, y + 25), (x - 12, y + 27), (x - 19, y + 16)], fill=pen, width=4, joint="curve")
    top = y0 - 4
    # Irregular loops mimic a pen correction visually. Its value is deliberately outside the read contract.
    draw.line([(x + 20, top + 5), (x + 10, top + 3), (x + 2, top + 12), (x + 1, top + 26),
               (x + 10, top + 34), (x + 20, top + 26), (x + 17, top + 17), (x + 5, top + 20)],
              fill=pen, width=4, joint="curve")
    draw.line([(x + 30, top + 19), (x + 40, top + 21), (x + 48, top + 12), (x + 45, top + 3),
               (x + 34, top + 3), (x + 30, top + 14), (x + 44, top + 22), (x + 41, top + 35)],
              fill=pen, width=4, joint="curve")


def load_fonts(font_dir, family):
    _, normal, bold, *_ = THEMES[family]
    fonts = [ImageFont.truetype(str(font_dir / filename), size) for filename, size in ((normal, 45), (bold, 40), (bold, 46))]
    assert min(fonts[0].getbbox(part)[3] - fonts[0].getbbox(part)[1] for part in "0123456789") >= 24
    return fonts


def render(page, scanned, seed, fonts):
    family = page["layout"]
    brand, _, _, metadata, columns, head_y, row_gap, totals_at, right = THEMES[family]
    body, heading, name = fonts
    paper = (252, 252, 252) if scanned else (255, 255, 255)
    image = Image.new("RGB", SIZE, paper)
    draw = ImageDraw.Draw(image)
    colors_and_borders(draw, family, brand, name)
    for label, x, y in metadata:
        draw.text((x, y), f"{label}: {page[label.lower()]}", font=body, anchor="lt", fill=BLACK)
    for index, (x, label) in enumerate(zip(columns, ("SKU", "Qty", "Price", "Amount"))):
        draw.text((x, head_y), label, font=heading, anchor="rt" if index and right else "lt", fill=BLACK)
    draw.line((113, head_y + 59, 1391, head_y + 59), fill=(59, 65, 68), width=4)
    for row, line in enumerate(page["lines"]):
        y = head_y + 104 + row_gap * row
        backdrop = paper
        if family == "wren" and row % 2:
            backdrop = (245, 246, 246)
            draw.rectangle((112, y - 20, 1393, y + 61), fill=backdrop)
        values = (line["sku"], str(line["qty"]), money(line["unit_cents"]), money(line["amount_cents"]))
        for col, (x, value) in enumerate(zip(columns, values)):
            anchor = "rt" if col and right else "lt"
            draw.text((x, y), value, font=body, anchor=anchor, fill=BLACK)
            if row != 1:
                continue
            x0, y0, x1, y1 = box = draw.textbbox((x, y), value, font=body, anchor=anchor)
            if page["reason"] == "handwritten_over" and col == (2 if family == "juniper" else 3):
                written_control(draw, box, True, family)
            elif page["reason"] == "handwritten_beside" and col == 1:
                written_control(draw, box, False, family)
            elif page["reason"] == "cropped_amount" and col == 3:
                width = round(draw.textlength(value[-1], font=body))
                draw.rectangle((x1 - width, y0 - 2, x1 + 3, y1 + 4), fill=backdrop)
            elif page["reason"] == "damaged_sku" and col == 0:
                middle = (x0 + x1) // 2
                draw.polygon(((middle - 13, y0 - 5), (middle + 18, y0 - 2), (middle + 14, y1 + 3), (middle - 16, y1)),
                             fill=(149, 153, 152))
    for line, title in enumerate(("Freight", "Total")):
        x, y = totals_at[0], totals_at[1] + line * 76
        label = f"{title}: "
        amount = money(page[title.lower() + "_cents"])
        draw.text((x, y), label + amount, font=body, anchor="lt", fill=BLACK)
        if title == "Total" and page["reason"] == "damaged_total":
            digit = x + round(draw.textlength(label + amount[:2], font=body))
            draw.polygon(((digit - 4, y - 3), (digit + 25, y + 1), (digit + 23, y + 36), (digit - 3, y + 34)),
                         fill=(166, 168, 166))
    if scanned:
        rng = random.Random(seed)
        angle = rng.choice((-0.77, -0.49, 0.43, 0.71, 0.87))
        image = image.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=paper).filter(ImageFilter.GaussianBlur(0.26))
        pixels = image.load()
        for _ in range(21_000):
            x, y = rng.randrange(SIZE[0]), rng.randrange(SIZE[1])
            intensity = rng.randint(1, 18)
            pixels[x, y] = tuple(max(0, value - intensity) for value in pixels[x, y])
    return image if page["reason"].startswith("handwritten") else image.convert("L")


def generate(output, font_dir, page_guard=None):
    pages, orders = create_facts()
    fonts = {family: load_fonts(font_dir, family) for family in THEMES}
    output.mkdir(parents=True)
    (output / "images").mkdir()
    truth = sorted((data for data, _, _ in pages), key=lambda page: page["file"])
    (output / "truth.json").write_text(json.dumps(truth, indent=2) + "\n", encoding="utf-8")
    with (output / "orders.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=("po", "sku", "qty", "unit_cents"), lineterminator="\n")
        writer.writeheader()
        writer.writerows(orders)
    for page, scanned, seed in pages:
        if page_guard:
            page_guard()
        with render(page, scanned, seed, fonts[page["layout"]]) as image:
            image.save(output / "images" / page["file"], format="PNG", compress_level=5)
    if page_guard:
        page_guard()
    return len(pages)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--font-dir", type=Path, default=Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("choose a new output directory")
    print(f"Wrote {generate(args.out, args.font_dir)} synthetic validation pages.")


if __name__ == "__main__":
    main()
