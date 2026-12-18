"""Normalize a divided oval when the two enclosed counters are diagonally offset."""
from collections import deque

import numpy as np
from PIL import Image


def enclosed_background(mask):
    height, width = mask.shape
    seen = mask.copy()
    holes = []
    for y, x in np.argwhere(~mask):
        if seen[y, x]:
            continue
        queue = deque([(int(y), int(x))])
        seen[y, x] = True
        component = []
        touches_border = False
        while queue:
            row, column = queue.popleft()
            component.append((row, column))
            if row in (0, height - 1) or column in (0, width - 1):
                touches_border = True
            for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                next_row, next_column = row + dy, column + dx
                if 0 <= next_row < height and 0 <= next_column < width and not seen[next_row, next_column]:
                    seen[next_row, next_column] = True
                    queue.append((next_row, next_column))
        if not touches_border:
            holes.append(component)
    return holes


def divided_oval(mask):
    height, width = mask.shape
    if not 16 <= height <= 66 or not .47 <= width / height <= 1.03:
        return False
    counters = [np.asarray(block) for block in enclosed_background(mask)
                if len(block) >= max(12, height * width * .035)]
    if len(counters) != 2:
        return False
    upper, lower = sorted(counters, key=lambda block: np.mean(block[:, 0]))
    top_y, top_x = np.mean(upper, axis=0)
    bottom_y, bottom_x = np.mean(lower, axis=0)
    difference = bottom_x - top_x
    imbalance = max(len(upper), len(lower)) / min(len(upper), len(lower))
    return (difference >= width * .095 and difference <= width * .52 and
            bottom_y - top_y >= height * .20 and bottom_y - top_y <= height * .53 and
            abs((top_x + bottom_x) / 2 - (width - 1) / 2) <= width * .12 and
            imbalance <= 2.15)


def remove_inner_stripes(gray, threshold):
    pixels = np.array(gray)
    occupied = np.any(pixels < threshold, axis=0)
    # The zero must be an isolated glyph. A decimal point fails the height gate.
    boundaries = np.where(np.diff(np.r_[False, occupied, False]))[0]
    for start, end in zip(boundaries[::2], boundaries[1::2]):
        ys = np.where(np.any(pixels[:, start:end] < threshold, axis=1))[0]
        if not len(ys):
            continue
        top, bottom = ys[0], ys[-1] + 1
        tile = pixels[top:bottom, start:end]
        mask = tile < threshold
        if not divided_oval(mask):
            continue
        h, w = mask.shape
        vertical_margin = max(3, round(h * .13))
        side_margin = max(3, round(w * .17))
        for row in range(vertical_margin, h - vertical_margin):
            ink = np.where(mask[row])[0]
            if len(ink) >= 3 and ink[-1] - ink[0] > side_margin * 2:
                tile[row, ink[0] + side_margin:ink[-1] - side_margin + 1] = 255
    return Image.fromarray(pixels)
