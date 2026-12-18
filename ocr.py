"""Read typed invoice fields from scan pixels and retain reviewer geometry."""
from dataclasses import dataclass
from datetime import date
import csv
import io
import math
import os
import re
from statistics import median
import subprocess

import numpy as np
from PIL import Image, ImageOps


COLUMNS = ("sku", "qty", "unit_cents", "amount_cents")
HEADINGS = ("sku", "qty", "price", "amount")
LABELS = {
    "invoice": "invoice",
    "date": "date",
    "po": "po",
    "freight": "freight_cents",
    "total": "total_cents",
}
MINIMUM_CONFIDENCE = 46


@dataclass(frozen=True)
class Word:
    text: str
    x: int
    y: int
    right: int
    bottom: int
    confidence: float

    @property
    def height(self):
        return self.bottom - self.y

    @property
    def cx(self):
        return (self.x + self.right) / 2

    @property
    def cy(self):
        return (self.y + self.bottom) / 2


def money(value):
    match = re.fullmatch(r"(-?)(\d{1,9})\.(\d{2})", value, flags=re.ASCII)
    if not match:
        return None
    sign, dollars, cents = match.groups()
    return (-1 if sign else 1) * (int(dollars) * 100 + int(cents))


def typed(field, text):
    if field in {"invoice", "po", "sku"}:
        length = 5 if field == "sku" else 6
        return text if re.fullmatch(rf"[0-9]{{{length}}}", text) else None
    if field == "date":
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
            try:
                return date.fromisoformat(text).isoformat()
            except ValueError:
                return None
        return None
    if field == "qty":
        return int(text) if re.fullmatch(r"-?[0-9]{1,6}", text) and int(text) else None
    candidate = money(text)
    if field == "freight_cents" and candidate is not None and candidate < 0:
        return None
    if field == "unit_cents" and candidate is not None and candidate <= 0:
        return None
    return candidate


def aligned(image):
    # Estimate page rotation from horizontal edge concentration without template coordinates.
    gray = ImageOps.grayscale(image)
    width = 580
    preview = gray.resize((width, round(gray.height * width / gray.width)), Image.Resampling.BILINEAR)
    edges = np.abs(np.diff(np.asarray(preview, dtype=np.int16), axis=0))
    y, x = np.nonzero(edges > 22)
    if not len(y):
        return image.convert("RGB"), 0.0
    weights = edges[y, x]
    x = x - width / 2

    def objective(angle):
        projected = np.rint(y - math.tan(math.radians(angle)) * x).astype(int) + 60
        return float(np.square(np.bincount(projected, weights=weights)).sum())

    angle = max((step / 4 for step in range(-18, 19)), key=lambda value: (objective(value), -abs(value)))
    return image.convert("RGB").rotate(angle, fillcolor=(255, 255, 255),
                                       resample=Image.Resampling.BICUBIC), angle


def recognize(pixels, engine, psm):
    compressed = io.BytesIO()
    pixels.save(compressed, format="PNG")
    result = subprocess.run([engine, "stdin", "stdout", "--dpi", "220", "--psm", str(psm), "-l", "eng", "tsv"],
                            input=compressed.getvalue(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=20, check=True, env={**os.environ, "OMP_THREAD_LIMIT": "1",
                                                         "OMP_NUM_THREADS": "1"})
    words = []
    records = csv.DictReader(io.StringIO(result.stdout.decode("utf-8")), delimiter="\t", quoting=csv.QUOTE_NONE)
    for record in records:
        if record.get("level") != "5" or not record.get("text", "").strip():
            continue
        x, y, width, height = (int(record[key]) for key in ("left", "top", "width", "height"))
        words.append(Word(record["text"].strip(), x, y, x + width, y + height, float(record["conf"])))
    return words


def group_rows(words):
    lines = []
    for word in sorted(words, key=lambda item: item.cy):
        if lines:
            center = median(item.cy for item in lines[-1])
            height = max(word.height, median(item.height for item in lines[-1]))
            if abs(word.cy - center) <= max(4.0, height * .44):
                lines[-1].append(word)
                continue
        lines.append([word])
    return [sorted(line, key=lambda item: item.x) for line in lines]


def merged_box(words):
    if not words:
        return None
    return [min(word.x for word in words), min(word.y for word in words),
            max(word.right for word in words), max(word.bottom for word in words)]


def read_token(field, words, inline=""):
    token = inline + "".join(word.text for word in words)
    confidence = min((word.confidence for word in words), default=-1.0)
    compact = all(right.x - left.right <= max(left.height, right.height) * .55
                  for left, right in zip(words, words[1:]))
    value = typed(field, token) if compact and confidence >= MINIMUM_CONFIDENCE else None
    return {"value": value, "text": token, "box": merged_box(words), "confidence": round(confidence, 1)}


def metadata(rows):
    found = {}
    labeled_rows = set()
    for index, row in enumerate(rows):
        for position, word in enumerate(row):
            match = re.fullmatch(r"(invoice|date|po|freight|total)(?::(.*))?", word.text, re.I)
            if not match:
                continue
            # The fixture has exact labels and isolated fields. Incidental duplicate labels fail closed.
            field = LABELS[match.group(1).lower()]
            tail = []
            if match.group(2):
                cell = read_token(field, [word], "")
                cell["text"] = match.group(2)
                cell["value"] = typed(field, cell["text"]) if cell["confidence"] >= MINIMUM_CONFIDENCE else None
            else:
                for candidate in row[position + 1:position + 5]:
                    if not re.fullmatch(r"[0-9.\-]+", candidate.text):
                        if candidate.text == ":" and not tail:
                            continue
                        break
                    tail.append(candidate)
                    if typed(field, "".join(item.text for item in tail)) is not None:
                        # Continue tightly adjacent fragments so the read cannot drop part of a printing.
                        continue
                cell = read_token(field, tail)
            labeled_rows.add(index)
            if field in found:
                found[field] = {"value": None, "text": "", "box": None, "confidence": -1.0}
            else:
                found[field] = cell
    return found, labeled_rows


def all_columns(row):
    tags = [word.text.lower().rstrip(":") for word in row]
    if all(tag in tags for tag in HEADINGS):
        words = [row[tags.index(tag)] for tag in HEADINGS]
        return words if all(left.cx < right.cx for left, right in zip(words, words[1:])) else None
    return None


def table(rows, labeled_rows, metadata_values):
    headers = [(index, words) for index, row in enumerate(rows) if (words := all_columns(row))]
    if len(headers) != 1:
        return [], ["table_heading_unreadable"]
    index, words = headers[0]
    midpoints = [(left.cx + right.cx) / 2 for left, right in zip(words, words[1:])]
    head_bottom = max(word.bottom for word in words)
    bottoms = [metadata_values[key]["box"][1] for key in ("freight_cents", "total_cents")
               if key in metadata_values and metadata_values[key]["box"] and metadata_values[key]["box"][1] > head_bottom]
    if not bottoms:
        return [], ["table_end_unreadable"]

    below = []
    for number, row in enumerate(rows[index + 1:], index + 1):
        if median(word.cy for word in row) >= min(bottoms) or number in labeled_rows:
            continue
        relevant = [word for word in row if words[0].cx - 150 <= word.cx <= words[-1].cx + 160]
        if not any(re.search(r"[0-9]", word.text) for word in relevant):
            continue
        buckets = [[], [], [], []]
        for word in relevant:
            column = sum(word.cx > boundary for boundary in midpoints)
            buckets[column].append(word)
        below.append({field: read_token(field, bucket) for field, bucket in zip(COLUMNS, buckets)})
    return below, ([] if 2 <= len(below) <= 5 else ["table_row_count"])


def decode(words):
    rows = group_rows(words)
    fields, labeled = metadata(rows)
    lines, issues = table(rows, labeled, fields)
    return {
        **{key: value["value"] for key, value in fields.items()},
        "fields": fields,
        "lines": [{key: item["value"] for key, item in line.items()} for line in lines],
        "cells": lines,
        "issues": issues,
    }


def assess_ink(rgb, fields, cells):
    # Gate blue marks near typed values. Colored page branding elsewhere is irrelevant.
    pixels = np.asarray(rgb, dtype=np.int16)
    blue = (pixels[:, :, 2] - pixels[:, :, 0] >= 47) & (pixels[:, :, 2] - pixels[:, :, 1] >= 20)
    for candidate in [*fields.values(), *(item for row in cells for item in row.values())]:
        if not candidate["box"]:
            continue
        x, y, right, bottom = candidate["box"]
        height = bottom - y
        margin = max(20, min(height, 40))
        x0, y0 = max(0, x - margin), max(0, y - margin // 2)
        x1, y1 = min(rgb.width, right + margin), min(rgb.height, bottom + margin // 2)
        dots_y, dots_x = np.nonzero(blue[y0:y1, x0:x1])
        if len(dots_x) >= 50 and np.ptp(dots_x) >= 7 and np.ptp(dots_y) >= 5:
            return [int(x0 + dots_x.min()), int(y0 + dots_y.min()),
                    int(x0 + dots_x.max()) + 1, int(y0 + dots_y.max()) + 1]
    return None


def known_value(scan):
    return {**{field: scan.get(field) for field in LABELS.values()}, "lines": scan["lines"]}


def page_controls(scan, expected_lines):
    value = known_value(scan)
    issues = list(scan["issues"])
    issues.extend("unreadable_" + field for field in LABELS.values() if value[field] is None)
    lines = value["lines"]
    if any(cell is None for line in lines for cell in line.values()):
        issues.append("unreadable_table_cell")
    seen = [line["sku"] for line in lines if line["sku"] is not None]
    if len(seen) != len(set(seen)):
        issues.append("duplicate_sku")
    if any(None not in (line["qty"], line["unit_cents"], line["amount_cents"]) and
           line["qty"] * line["unit_cents"] != line["amount_cents"] for line in lines):
        issues.append("line_arithmetic")
    if 2 <= len(lines) <= 5 and value["freight_cents"] is not None and value["total_cents"] is not None:
        amounts = [line["amount_cents"] for line in lines]
        if None not in amounts and sum(amounts) + value["freight_cents"] != value["total_cents"]:
            issues.append("total_arithmetic")
    if value["po"] is not None:
        reference = expected_lines.get(value["po"])
        if reference is None:
            issues.append("unknown_po")
        elif 2 <= len(lines) <= 5 and all(None not in (line["sku"], line["qty"], line["unit_cents"]) for line in lines):
            observed = {line["sku"]: (line["qty"], line["unit_cents"]) for line in lines}
            if observed != reference:
                issues.append("po_line_mismatch")
    return issues


def completeness(scan):
    return (len(scan["issues"]) * -4 +
            sum(scan.get(key) is not None for key in LABELS.values()) +
            sum(value is not None for row in scan["lines"] for value in row.values()))


def syntactically_complete(scan):
    return not scan["issues"] and all(scan.get(field) is not None for field in LABELS.values()) and all(
        value is not None for line in scan["lines"] for value in line.values())


def inspect(image, engine, orders):
    corrected, angle = aligned(image)
    gray = ImageOps.grayscale(corrected)
    contrast = ImageOps.autocontrast(gray, cutoff=.7)
    primary = decode(recognize(gray, engine, 11))
    secondary = decode(recognize(contrast, engine, 6))
    scans = [primary, secondary]
    if (known_value(primary) != known_value(secondary) or
            not all(syntactically_complete(item) for item in scans)):
        scans.append(decode(recognize(contrast, engine, 4)))
    complete = [scan for scan in scans if syntactically_complete(scan)]
    if len(complete) < 2 and len(scans) > 2:
        scans.append(decode(recognize(gray, engine, 3)))
        complete = [scan for scan in scans if syntactically_complete(scan)]
    best = max(scans, key=completeness)
    candidate = known_value(best)
    matches = sum(candidate == known_value(scan) for scan in complete)
    issues = page_controls(best, orders)
    if matches < 2 or any(candidate != known_value(scan) for scan in complete):
        issues.append("ocr_disagreement")
    ink = assess_ink(corrected, best["fields"], best["cells"])
    if ink:
        issues.insert(0, "blue_ink_near_value")
    return {
        **candidate,
        "issues": list(dict.fromkeys(issues)),
        "angle": angle,
        "pixel_size": [corrected.width, corrected.height],
        "matching_reads": matches,
        "reads": len(scans),
        "ink_box": ink,
        "fields": best["fields"],
        "cells": best["cells"],
    }
