import copy
import tempfile
import unittest
from pathlib import Path

from extract import assign_dispositions, read_orders, seal
from ocr import Word, decode, page_controls, typed


def words(y, values):
    return [Word(word, x, y, x + len(word) * 12, y + 25, 88.0) for x, word in values]


class ReaderTests(unittest.TestCase):
    def sample(self):
        return [
            *words(230, [(110, "PO:"), (220, "003456")]),
            *words(278, [(110, "Date:"), (220, "2026-09-16")]),
            *words(325, [(110, "Invoice:"), (220, "001234")]),
            *words(520, [(170, "SKU"), (620, "Qty"), (840, "Price"), (1100, "Amount")]),
            *words(590, [(170, "00003"), (620, "2"), (840, "12.30"), (1100, "24.60")]),
            *words(660, [(170, "00004"), (620, "-1"), (840, "5.50"), (1100, "-5.50")]),
            *words(813, [(940, "Freight:"), (1125, "1.00")]),
            *words(880, [(940, "Total:"), (1125, "20.10")]),
        ]

    def reference(self):
        return {"003456": {"00003": (2, 1230), "00004": (-1, 550)}}

    def test_separate_metadata_and_signed_lines(self):
        result = decode(self.sample())
        self.assertEqual(result["invoice"], "001234")
        self.assertEqual(result["date"], "2026-09-16")
        self.assertEqual(result["po"], "003456")
        self.assertEqual(result["total_cents"], 2010)
        self.assertEqual(page_controls(result, self.reference()), [])

    def test_same_total_amount_swap_fails_its_lines(self):
        result = decode(self.sample())
        left, right = result["lines"]
        left["amount_cents"], right["amount_cents"] = right["amount_cents"], left["amount_cents"]
        self.assertEqual(page_controls(result, self.reference()), ["line_arithmetic"])

    def test_missing_prices_are_held_without_using_po(self):
        result = decode([word for word in self.sample() if word.text != "12.30"])
        self.assertIsNone(result["lines"][0]["unit_cents"])
        self.assertIn("unreadable_table_cell", page_controls(result, self.reference()))

    def test_matching_totals_with_po_difference_held(self):
        result = decode(self.sample())
        self.assertEqual(page_controls(result, {"003456": {"00003": (1, 1230), "00004": (-1, 550)}}),
                         ["po_line_mismatch"])

    def test_blank_field_and_invalid_date_remain_unknown(self):
        self.assertIsNone(typed("date", "2026-02-30"))
        self.assertIsNone(typed("po", "03456"))
        self.assertIsNone(typed("amount_cents", "0.5"))
        self.assertIsNone(typed("unit_cents", "-1.00"))
        self.assertIsNone(typed("qty", "1O"))

    def test_orders_duplicate_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            read_orders(b"po,sku,qty,unit_cents\n003456,00003,2,1230\n003456,00003,2,1230\n")

    def test_possible_duplicate_holds_both(self):
        page = {"invoice": "001234", "po": "003456", "sha256": "test-digest", "issues": []}
        pages = [page, copy.deepcopy(page)]
        assign_dispositions(pages)
        self.assertEqual([item["status"] for item in pages], ["HOLD", "HOLD"])
        self.assertEqual(page["issues"], ["potential_duplicate"])

    def test_seal_never_overwrites(self):
        with tempfile.TemporaryDirectory() as temporary:
            result = Path(temporary) / "predictions.json"
            seal(result, b"first")
            with self.assertRaises(FileExistsError):
                seal(result, b"second")
            self.assertEqual(result.read_bytes(), b"first")
            self.assertEqual(list(result.parent.iterdir()), [result])


if __name__ == "__main__":
    unittest.main()
