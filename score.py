"""Score a hash-locked extraction against an independently authored truth set."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from extract import seal


METADATA = ("invoice", "date", "po", "freight_cents", "total_cents")
LINE_FIELDS = ("sku", "qty", "unit_cents", "amount_cents")


def index(records):
    result = {}
    for item in records:
        name = item["file"]
        if name in result:
            raise ValueError("Duplicate source filename in score input")
        result[name] = item
    return result


def count_fields(observed, expected, counts):
    differences = []
    for field in METADATA:
        equal = observed.get(field) == expected[field]
        counts[field]["correct"] += equal
        counts[field]["expected"] += 1
        if not equal:
            differences.append(field)
    for number, row in enumerate(expected["lines"]):
        actual = observed["lines"][number] if number < len(observed["lines"]) else {}
        for field in LINE_FIELDS:
            equal = actual.get(field) == row[field]
            key = "line_" + field
            counts[key]["correct"] += equal
            counts[key]["expected"] += 1
            if not equal:
                differences.append(f"row_{number + 1}_{field}")
    if len(observed["lines"]) != len(expected["lines"]):
        differences.append("line_count")
    return differences


def score(predictions, truth):
    observed = index(predictions["pages"])
    expected = index(truth)
    if not expected or set(observed) != set(expected):
        raise ValueError("Prediction and truth must contain exactly the same nonempty source-file set")
    families = {}
    fields = {key: Counter(correct=0, expected=0)
              for key in (*METADATA, *("line_" + field for field in LINE_FIELDS))}
    records = []
    for name in sorted(expected):
        actual, wanted = observed[name], expected[name]
        if actual["page"] != 1 or actual["status"] not in {"HOLD", "CLEAR"}:
            raise ValueError("Invalid prediction disposition or source page")
        family = families.setdefault(wanted["layout"], Counter(
            pages=0, eligible=0, exact_clears=0, false_clears=0, holds=0,
            exceptions=0, safely_held_exceptions=0, elapsed_ms=0,
        ))
        clear = actual["status"] == "CLEAR"
        eligible = not wanted["reason"]
        differences = count_fields(actual, wanted, fields) if eligible else []
        exact_clear = clear and eligible and not differences
        false_clear = clear and not exact_clear
        family.update(pages=1, eligible=int(eligible), exact_clears=int(exact_clear),
                      false_clears=int(false_clear), holds=int(not clear),
                      exceptions=int(not eligible), safely_held_exceptions=int(not eligible and not clear),
                      elapsed_ms=actual["elapsed_ms"])
        records.append({"file": name, "layout": wanted["layout"], "expected_hold_reason": wanted["reason"],
                        "status": actual["status"], "exact_clear": exact_clear, "false_clear": false_clear,
                        "eligible_field_differences": differences})
    summary = Counter()
    for family in families.values():
        summary.update(family)
    return {"summary": dict(summary), "families": {key: dict(value) for key, value in sorted(families.items())},
            "eligible_fields": {key: dict(value) for key, value in fields.items()}, "records": records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions", required=True, type=Path)
    parser.add_argument("--prediction-sha256", required=True)
    parser.add_argument("--truth", required=True, type=Path)
    parser.add_argument("--result", required=True, type=Path)
    args = parser.parse_args()
    predictions = args.predictions.read_bytes()
    sha256 = hashlib.sha256(predictions).hexdigest()
    if args.prediction_sha256.lower() != sha256:
        raise ValueError("Prediction hash did not match the sealed receipt")
    truth = args.truth.read_bytes()
    result = score(json.loads(predictions), json.loads(truth))
    result["prediction_sha256"] = sha256
    result["truth_sha256"] = hashlib.sha256(truth).hexdigest()
    seal(args.result, (json.dumps(result, indent=2, ensure_ascii=True) + "\n").encode("utf-8"))
    print(json.dumps(result["summary"]))


if __name__ == "__main__":
    main()
