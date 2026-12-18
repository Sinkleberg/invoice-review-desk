"""Produce a fresh, sealed prediction file from images and separated PO controls."""
import argparse
from collections import Counter
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from time import perf_counter

from PIL import Image, UnidentifiedImageError

from ocr import inspect, typed


VERSION = "invoice-review-desk-v1"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_orders(data):
    reference = {}
    rows = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    if rows.fieldnames != ["po", "sku", "qty", "unit_cents"]:
        raise ValueError("Expected PO columns po,sku,qty,unit_cents")
    for row in rows:
        if None in row or any(value is None for value in row.values()):
            raise ValueError("Malformed PO reference row")
        po, sku = row["po"], row["sku"]
        qty = typed("qty", row["qty"])
        unit = row["unit_cents"]
        if (typed("po", po) is None or typed("sku", sku) is None or qty is None or
                not re.fullmatch(r"[0-9]{1,10}", unit) or int(unit) <= 0):
            raise ValueError("Malformed PO reference value")
        lines = reference.setdefault(po, {})
        if sku in lines:
            raise ValueError("Duplicate PO/SKU reference")
        lines[sku] = qty, int(unit)
    if not reference:
        raise ValueError("PO reference is empty")
    return reference


def seal(path, payload):
    # A hard link introduces the completed, flushed result atomically only if the destination is new.
    file = tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, prefix=".pending-", delete=False)
    temporary = Path(file.name)
    try:
        with file:
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())
        os.link(temporary, path)
    finally:
        temporary.unlink()


def scan(path, engine, orders):
    started = perf_counter()
    data = path.read_bytes()
    try:
        with Image.open(io.BytesIO(data)) as picture:
            if picture.format != "PNG" or picture.size != (1500, 1900) or picture.mode not in ("RGB", "L"):
                raise ValueError("Unsupported image envelope")
            observation = inspect(picture, engine, orders)
    except (UnidentifiedImageError, OSError, ValueError, subprocess.SubprocessError) as error:
        observation = {
            "invoice": None, "po": None, "date": None, "freight_cents": None, "total_cents": None,
            "lines": [], "fields": {}, "cells": [], "pixel_size": None, "angle": None, "ink_box": None,
            "matching_reads": 0, "reads": 0, "issues": ["raster_or_engine_error"],
            "error_type": type(error).__name__,
        }
    return {**observation, "file": path.name, "page": 1, "sha256": digest(data),
            "elapsed_ms": round((perf_counter() - started) * 1000)}


def assign_dispositions(pages):
    invoices = Counter(page["invoice"] for page in pages if page["invoice"] is not None)
    orders = Counter(page["po"] for page in pages if page["po"] is not None)
    inputs = Counter(page["sha256"] for page in pages)
    for page in pages:
        if invoices[page["invoice"]] > 1 or orders[page["po"]] > 1 or inputs[page["sha256"]] > 1:
            page["issues"].append("potential_duplicate")
        page["status"] = "HOLD" if page["issues"] else "CLEAR"


def extract(images, orders_file, destination, engine):
    if destination.exists() or not destination.parent.is_dir():
        raise ValueError("Supply a fresh result filename in an existing directory")
    if not images.is_dir() or images.is_symlink():
        raise ValueError("Supply a local image directory")
    pictures = sorted(images.glob("*.png"))
    if not pictures or not all(path.is_file() and not path.is_symlink() and
                               re.fullmatch(r"[a-z0-9_-]+\.png", path.name) for path in pictures):
        raise ValueError("Expected regular opaque lowercase PNG files")
    reference_bytes = orders_file.read_bytes()
    orders = read_orders(reference_bytes)
    authorized_engine = shutil.which(engine)
    if not authorized_engine:
        raise ValueError("A local Tesseract executable is required")
    version = subprocess.run([authorized_engine, "--version"], capture_output=True, text=True,
                             timeout=8, check=True).stdout.splitlines()[0]
    pages = [scan(path, authorized_engine, orders) for path in pictures]
    assign_dispositions(pages)
    sources = [Path(__file__), Path(__file__).with_name("ocr.py")]
    result = {"schema": VERSION, "engine": version,
              "source_sha256": {source.name: digest(source.read_bytes()) for source in sources},
              "orders_sha256": digest(reference_bytes), "pages": pages}
    payload = (json.dumps(result, indent=2, ensure_ascii=True) + "\n").encode("utf-8")
    seal(destination, payload)
    return {
        "pages": len(pages), "clear": sum(page["status"] == "CLEAR" for page in pages),
        "hold": sum(page["status"] == "HOLD" for page in pages), "prediction_sha256": digest(payload),
        "source_sha256": result["source_sha256"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", required=True, type=Path)
    parser.add_argument("--orders", required=True, type=Path)
    parser.add_argument("--predictions", required=True, type=Path)
    parser.add_argument("--tesseract", default="tesseract")
    args = parser.parse_args()
    print(json.dumps(extract(args.images, args.orders, args.predictions, args.tesseract)))


if __name__ == "__main__":
    main()
