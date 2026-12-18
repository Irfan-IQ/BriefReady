"""Evaluate saved analysis JSON against reviewed benchmark alignments.

Usage: python scripts/evaluate_phase4.py --predictions runs.json --matches matches.json
Predictions: {case_id: AnalysisResponse JSON}. Matches: {case_id: {predicted_id: gold_index}}.
Alignments are reviewed by a person; the production embedding model does not grade itself.
"""

import argparse
import json
import re
from collections import Counter
from pathlib import Path


BENCHMARK = Path(__file__).with_name("phase4_benchmark.json")


def ratio(numerator, denominator):
    return round(numerator / denominator, 4) if denominator else None


def f1(precision, recall):
    return round(2 * precision * recall / (precision + recall), 4) if precision is not None and recall is not None and precision + recall else 0.0


def evaluate(cases, predictions, matches):
    totals = Counter()
    category_counts = Counter()
    category_correct = Counter()
    confusion = {field: Counter() for field in ("category", "status", "modality", "polarity")}
    errors = []
    evaluated_cases = 0
    for case in cases:
        case_id = case["id"]
        if case_id not in predictions or case_id not in matches:
            errors.append({"case": case_id, "error": "prediction or reviewed alignment missing"})
            continue
        predicted = predictions[case_id]
        gold = case["expected"]
        requirements = predicted.get("requirements", [])
        by_id = {item["id"]: item for item in requirements}
        mapping = matches[case_id]
        if len(by_id) != len(requirements) or any(pid not in by_id or not isinstance(index, int) or index >= len(gold) or index < 0
                                                    for pid, index in mapping.items()) or len(set(mapping.values())) != len(mapping):
            errors.append({"case": case_id, "error": "invalid or duplicate alignment"})
            continue
        evaluated_cases += 1
        tp = len(mapping)
        totals.update(tp=tp, fp=len(requirements) - tp, fn=len(gold) - tp)
        for item in requirements:
            if item["id"] not in mapping:
                errors.append({"case": case_id, "requirement": item["id"], "error": "unmatched predicted requirement"})
        for index in range(len(gold)):
            if index not in mapping.values():
                errors.append({"case": case_id, "gold_index": index, "error": "missing expected requirement"})
        for pid, index in mapping.items():
            item = by_id[pid]
            expected = gold[index]
            for field in ("category", "status", "modality", "polarity"):
                category_counts[field] += 1
                category_correct[field] += item.get(field) == expected[field]
                confusion[field][(expected[field], item.get(field))] += 1
                if item.get(field) != expected[field]:
                    errors.append({"case": case_id, "requirement": pid, "error": f"{field}: {item.get(field)} != {expected[field]}"})
            evidence = item.get("evidence", [])
            valid = bool(evidence) and all(e.get("quote") == case["text"][e.get("start", -1):e.get("end", -1)]
                                           for e in evidence)
            grounded = any(expected["evidence"] in e.get("quote", "") or e.get("quote", "") in expected["evidence"]
                           for e in evidence if e.get("quote"))
            totals.update(evidence_count=1, evidence_valid=int(valid), evidence_grounded=int(grounded))
            if not valid or not grounded:
                errors.append({"case": case_id, "requirement": pid, "error": "invalid or ungrounded evidence"})
        confirmed = [item for item in requirements if item.get("status") == "confirmed"]
        unsupported = [item for item in confirmed if item["id"] not in mapping or
                       gold[mapping[item["id"]]]["status"] != "confirmed" or
                       gold[mapping[item["id"]]]["polarity"] != item.get("polarity") or
                       any(phrase.casefold() in item["statement"].casefold() for phrase in case.get("forbidden", []))]
        totals.update(confirmed=len(confirmed), unsupported_confirmed=len(unsupported))
        normalized = [re.sub(r"\W+", " ", item["statement"].casefold()).strip() for item in requirements]
        totals.update(duplicate=max(0, len(normalized) - len(set(normalized))))
        missed_evidence = [gold[index]["evidence"] for index in range(len(gold)) if index not in mapping.values()]
        omissions = [f.get("source_quote", "") for f in predicted.get("verification", {}).get("coverage_findings", [])
                     if f.get("state") == "potential_omission"]
        hit = sum(any(quote and (quote in evidence or evidence in quote) for evidence in missed_evidence)
                  for quote in omissions)
        found = sum(any(evidence and (evidence in quote or quote in evidence) for quote in omissions)
                    for evidence in missed_evidence)
        totals.update(omission_tp=hit, omission_fp=len(omissions) - hit, omission_fn=len(missed_evidence) - found)
        expected_conflict = case["type"] in {"conflict", "contradiction"}
        found_conflict = any(q.get("ambiguity") == "conflict" for q in predicted.get("questions", []))
        totals.update(conflict_cases=int(expected_conflict), conflict_correct=int(expected_conflict == found_conflict))
        expected_topics = case.get("clarification_topics", [])
        question_text = " ".join(q.get("question", "") for q in predicted.get("questions", [])).casefold()
        totals.update(question_topics=len(expected_topics), question_hits=sum(
            bool(set(re.findall(r"[a-z]{4,}", topic.casefold())) & set(re.findall(r"[a-z]{4,}", question_text)))
            for topic in expected_topics))
    precision = ratio(totals["tp"], totals["tp"] + totals["fp"])
    recall = ratio(totals["tp"], totals["tp"] + totals["fn"])
    macro = {}
    for field, cells in confusion.items():
        labels = {gold for gold, _ in cells} | {pred for _, pred in cells}
        scores = []
        for label in labels:
            true_positive = cells[(label, label)]
            label_precision = ratio(true_positive, sum(count for (_, pred), count in cells.items() if pred == label))
            label_recall = ratio(true_positive, sum(count for (gold, _), count in cells.items() if gold == label))
            scores.append(f1(label_precision, label_recall))
        macro[field] = ratio(sum(scores), len(scores))
    omission_precision = ratio(totals["omission_tp"], totals["omission_tp"] + totals["omission_fp"])
    omission_recall = ratio(totals["omission_tp"], totals["omission_tp"] + totals["omission_fn"])
    return {"evaluated_cases": evaluated_cases,
            "extraction_precision": precision, "extraction_recall": recall, "extraction_f1": f1(precision, recall),
            "attribute_accuracy": {field: ratio(category_correct[field], category_counts[field]) for field in category_counts},
            "classification_macro_f1": macro,
            "evidence_reference_validity": ratio(totals["evidence_valid"], totals["evidence_count"]),
            "evidence_grounding_accuracy": ratio(totals["evidence_grounded"], totals["evidence_count"]),
            "unsupported_confirmed_claim_rate": ratio(totals["unsupported_confirmed"], totals["confirmed"]),
            "contradiction_detection_accuracy": ratio(totals["conflict_correct"], evaluated_cases),
            "clarification_topic_recall": ratio(totals["question_hits"], totals["question_topics"]),
            "omission_precision": omission_precision, "omission_recall": omission_recall,
            "duplicate_requirement_count": totals["duplicate"], "errors": errors}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--predictions", type=Path)
    parser.add_argument("--matches", type=Path)
    args = parser.parse_args()
    cases = json.loads(BENCHMARK.read_text(encoding="utf-8"))
    for case in cases:
        for item in case["expected"]:
            if item["evidence"] not in case["text"]:
                raise ValueError(f"{case['id']}: gold evidence absent from source")
    if not args.predictions or not args.matches:
        print(json.dumps({"cases": len(cases), "gold_requirements": sum(len(c["expected"]) for c in cases),
                          "status": "validated; supply predictions and reviewed alignments for accuracy metrics"}, indent=2))
        return
    result = evaluate(cases, json.loads(args.predictions.read_text(encoding="utf-8")),
                      json.loads(args.matches.read_text(encoding="utf-8")))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
