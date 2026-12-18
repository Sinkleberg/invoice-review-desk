import copy
import unittest

from score import score


class ScoreTests(unittest.TestCase):
    def fixture(self):
        observed = {"file": "a.png", "page": 1, "status": "CLEAR", "elapsed_ms": 4,
                    "invoice": "012345", "date": "2026-09-10", "po": "008762",
                    "freight_cents": 0, "total_cents": 2000, "lines": [
                        {"sku": "00003", "qty": 1, "unit_cents": 1500, "amount_cents": 1500},
                        {"sku": "00004", "qty": 1, "unit_cents": 500, "amount_cents": 500},
                    ]}
        return observed, {**copy.deepcopy(observed), "layout": "holdout", "reason": ""}

    def test_eligible_exact_pass(self):
        page, truth = self.fixture()
        result = score({"pages": [page]}, [truth])
        self.assertEqual(result["summary"]["exact_clears"], 1)
        self.assertEqual(result["eligible_fields"]["line_sku"], {"correct": 2, "expected": 2})

    def test_equal_total_swap_on_eligible_page_is_a_false_clear(self):
        page, truth = self.fixture()
        page["lines"][0]["amount_cents"], page["lines"][1]["amount_cents"] = 500, 1500
        result = score({"pages": [page]}, [truth])
        self.assertEqual(result["summary"]["false_clears"], 1)
        self.assertEqual(result["eligible_fields"]["line_amount_cents"]["correct"], 0)

    def test_exception_cleared_is_false_even_when_typed_values_match(self):
        page, truth = self.fixture()
        truth["reason"] = "handwriting"
        result = score({"pages": [page]}, [truth])
        self.assertEqual(result["summary"]["false_clears"], 1)
        self.assertEqual(result["summary"]["safely_held_exceptions"], 0)

    def test_no_clear_coverage_for_holding_everything(self):
        page, truth = self.fixture()
        page["status"] = "HOLD"
        result = score({"pages": [page]}, [truth])
        self.assertEqual(result["summary"]["exact_clears"], 0)
        self.assertEqual(result["summary"]["holds"], 1)

    def test_dropped_file_cannot_score(self):
        _, truth = self.fixture()
        with self.assertRaisesRegex(ValueError, "same nonempty"):
            score({"pages": []}, [truth])


if __name__ == "__main__":
    unittest.main()
