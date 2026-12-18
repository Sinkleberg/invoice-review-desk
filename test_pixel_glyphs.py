import unittest

import numpy as np
from PIL import Image, ImageDraw

from pixel_glyphs import remove_inner_stripes


class PixelTests(unittest.TestCase):
    def test_slash_inside_oval_removed_while_outline_remains(self):
        image = Image.new("L", (30, 38), 255)
        pen = ImageDraw.Draw(image)
        pen.ellipse((4, 3, 24, 33), outline=0, width=3)
        pen.line((9, 26, 18, 10), fill=0, width=3)
        processed = remove_inner_stripes(image, 140)
        self.assertGreater(np.sum(np.asarray(processed) == 255), np.sum(np.asarray(image) == 255))
        self.assertEqual(processed.getpixel((14, 3)), 0)
        self.assertEqual(processed.getpixel((14, 33)), 0)

    def test_stacked_counters_with_horizontal_partition_preserved(self):
        image = Image.new("L", (30, 38), 255)
        pen = ImageDraw.Draw(image)
        pen.ellipse((4, 3, 24, 33), outline=0, width=3)
        pen.line((5, 18, 23, 18), fill=0, width=3)
        self.assertEqual(remove_inner_stripes(image, 140).tobytes(), image.tobytes())

    def test_missing_digit_not_constructed_from_whitespace(self):
        image = Image.new("L", (30, 38), 255)
        self.assertEqual(remove_inner_stripes(image, 140).tobytes(), image.tobytes())


if __name__ == "__main__":
    unittest.main()
