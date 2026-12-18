"""Produce a fresh, sealed prediction file from images and separated PO controls."""
import argparse
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
from time import perf_counter

from PIL import Image, UnidentifiedImageError

from extract import assign_dispositions, digest, read_orders, seal
from ocr_v2 import inspect_v2


VERSION = "invoice-review-desk-v2"


def scan(path, engine, orders):
    started = perf_counter()
    data = path.read_bytes()
    try:
        with Image.open(io.BytesIO(data)) as picture:
            if picture.format != "PNG" or picture.size != (1500, 1900) or picture.mode not in ("RGB", "L"):
                raise ValueError("Unsupported image envelope")
            observation = inspect_v2(picture, engine, orders)
    except (UnidentifiedImageError, OSError, ValueError, subprocess.SubprocessError) as error:
        observation = {
            "invoice": None, "po": None, "date": None, "freight_cents": None, "total_cents": None,
            "lines": [], "fields": {}, "cells": [], "pixel_size": None, "angle": None, "ink_box": None,
            "matching_reads": 0, "reads": 0, "issues": ["raster_or_engine_error"],
            "error_type": type(error).__name__,
        }
    return {**observation, "file": path.name, "page": 1, "sha256": digest(data),
            "elapsed_ms": round((perf_counter() - started) * 1000)}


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
    sources = [Path(__file__).with_name(name) for name in ("extract.py", "ocr.py", "extract_v2.py", "ocr_v2.py", "pixel_glyphs.py")]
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
