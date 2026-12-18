"""Locate debated numeric boxes geometrically and re-read their pixels."""
from collections import Counter
from copy import deepcopy
from statistics import median
import csv
import io
import os
import subprocess

from PIL import Image, ImageOps
from pixel_glyphs import remove_inner_stripes

from ocr import (COLUMNS, LABELS, Word, aligned, assess_ink, completeness, decode, known_value,
                 page_controls, recognize, syntactically_complete, typed)


def read_strips(gray, engine, slots, threshold):
    # Center each candidate on its own strip to suppress surrounding print. The bands
    # preserve a row index without relying on recognized separators or supplying a value.
    width, pitch = 1120, 156
    atlas = Image.new("L", (width, pitch * len(slots)), 255)
    for index, (_, _, box) in enumerate(slots):
        left, top, right, bottom = box
        cell = gray.crop((max(0, left - 12), max(0, top - 9),
                          min(gray.width, right + 12), min(gray.height, bottom + 9)))
        cell = ImageOps.autocontrast(cell)
        cell = remove_inner_stripes(cell, threshold or 138)
        cell = cell.resize((cell.width * 2, cell.height * 2), Image.Resampling.BICUBIC)
        if threshold:
            cell = cell.point(lambda shade: 255 if shade >= threshold else 0)
        if cell.height >= pitch - 9 or cell.width >= width - 80:
            continue
        atlas.paste(cell, (32, index * pitch + (pitch - cell.height) // 2))

    buffer = io.BytesIO()
    atlas.save(buffer, format="PNG")
    result = subprocess.run([
        engine, "stdin", "stdout", "--dpi", "220", "-l", "eng", "--psm", "6",
        "-c", "tessedit_char_whitelist=0123456789.-", "-c", "load_system_dawg=0",
        "-c", "load_freq_dawg=0", "tsv",
    ], input=buffer.getvalue(), capture_output=True, check=True, timeout=20,
        env={**os.environ, "OMP_THREAD_LIMIT": "1", "OMP_NUM_THREADS": "1"})
    bands = [[] for _ in slots]
    for row in csv.DictReader(io.StringIO(result.stdout.decode("utf-8")), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row.get("level") != "5" or not row.get("text", "").strip():
            continue
        left, top, w, h = (int(row[key]) for key in ("left", "top", "width", "height"))
        index = int((top + h / 2) // pitch)
        bands[index].append(Word(row["text"].strip(), left, top, left + w, top + h, float(row["conf"])))
    response = []
    for (name, _, _), words in zip(slots, bands):
        ordered = sorted(words, key=lambda word: word.x)
        text = "".join(word.text for word in ordered)
        confidence = min((word.confidence for word in ordered), default=-1.0)
        gap_consistent = all(right.x - left.right <= max(left.height, right.height) * .65
                             for left, right in zip(ordered, ordered[1:]))
        response.append((typed(name, text) if gap_consistent and confidence >= 42 else None,
                         text, round(confidence, 1)))
    return response


def row_center(row):
    positions = [(item["box"][1] + item["box"][3]) / 2 for item in row.values() if item["box"]]
    return median(positions) if positions else None


def stable_geometry(boxes):
    if not boxes:
        return None
    xs = [box[0] for box in boxes]
    ys = [box[1] for box in boxes]
    if max(xs) - min(xs) > 55 or max(ys) - min(ys) > 26:
        return None
    merged = [min(xs), min(ys), max(box[2] for box in boxes), max(box[3] for box in boxes)]
    if merged[2] - merged[0] > 420 or merged[3] - merged[1] > 47:
        return None
    return merged


def debated_slots(scans, best):
    slots = []
    unresolved = False

    def consider(name, index, cells):
        nonlocal unresolved
        observed = Counter(item["value"] for item in cells if item and item["value"] is not None)
        best_cell = best["fields"].get(name) if index is None else best["cells"][index][name]
        if best_cell and len(observed) == 1 and observed[best_cell["value"]] >= 2:
            return
        boxes = [item["box"] for item in cells if item and item["box"]]
        box = stable_geometry(boxes)
        if box:
            slots.append((name, index, box))
        else:
            unresolved = True

    for name in LABELS.values():
        consider(name, None, [scan["fields"].get(name) for scan in scans])
    for number, best_row in enumerate(best["cells"]):
        center = row_center(best_row)
        candidates = []
        if center is not None:
            for scan in scans:
                physical = [row for row in scan["cells"] if row_center(row) is not None and
                            abs(row_center(row) - center) <= 22]
                if len(physical) == 1:
                    candidates.append(physical[0])
        for name in COLUMNS:
            consider(name, number, [row[name] for row in candidates])
    return slots, unresolved


def inspect_v2(image, engine, orders):
    rgb, angle = aligned(image)
    gray = ImageOps.grayscale(rgb)
    contrast = ImageOps.autocontrast(gray, cutoff=.7)
    scans = [decode(recognize(gray, engine, 11)), decode(recognize(contrast, engine, 6))]
    if (not all(syntactically_complete(scan) for scan in scans) or
            known_value(scans[0]) != known_value(scans[1])):
        scans.append(decode(recognize(contrast, engine, 4)))
        scans.append(decode(recognize(gray, engine, 3)))
    best = deepcopy(max(scans, key=completeness))
    complete = [scan for scan in scans if syntactically_complete(scan)]
    matches = sum(known_value(best) == known_value(scan) for scan in complete)
    agreement = matches >= 2 and matches == len(complete)
    ink = assess_ink(rgb, best["fields"], best["cells"])
    refined = []

    if not agreement and not ink and not best["issues"]:
        slots, unresolved = debated_slots(scans, best)
        row_counts = Counter(len(scan["lines"]) for scan in scans if not scan["issues"])
        if slots:
            full_gray = read_strips(gray, engine, slots, 0)
            binary = read_strips(gray, engine, slots, 165)
            retry_indices = [index for index, (first, second) in enumerate(zip(full_gray, binary))
                             if first[0] is None or first[0] != second[0]]
            alternate = dict(zip(retry_indices, read_strips(gray, engine,
                             [slots[index] for index in retry_indices], 192))) if retry_indices else {}
            for index, ((name, number, box), first, second) in enumerate(zip(slots, full_gray, binary)):
                votes = [item for item in (first, second, alternate.get(index)) if item and item[0] is not None]
                if len(votes) < 2 or len({item[0] for item in votes}) > 1:
                    unresolved = True
                    continue
                value, reading_text, _ = votes[0]
                reading = {"value": value, "text": reading_text, "box": box,
                           "confidence": min(item[2] for item in votes)}
                if number is None:
                    best[name] = value
                    best["fields"][name] = reading
                else:
                    best["lines"][number][name] = value
                    best["cells"][number][name] = reading
                refined.append({"field": name, "row": number + 1 if number is not None else None,
                                "box": box, "reads": [item[1] for item in votes]})
        agreement = not unresolved and row_counts[len(best["lines"])] >= 2 and syntactically_complete(best)
        ink = assess_ink(rgb, best["fields"], best["cells"])

    issues = page_controls(best, orders)
    if not agreement:
        issues.append("ocr_disagreement")
    if ink:
        issues.insert(0, "blue_ink_near_value")
    return {
        **known_value(best), "issues": list(dict.fromkeys(issues)), "angle": angle,
        "pixel_size": [rgb.width, rgb.height], "matching_reads": matches, "reads": len(scans),
        "ink_box": ink, "fields": best["fields"], "cells": best["cells"], "pixel_refined": refined,
    }
