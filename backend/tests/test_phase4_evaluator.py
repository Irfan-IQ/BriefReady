from scripts.evaluate_phase4 import evaluate


def test_reviewed_alignments_drive_precision_and_unsupported_claim_rate():
    text = "Build a contact form."
    case = {"id": "sample", "type": "simple", "text": text,
            "expected": [{"statement": "Contact form", "category": "feature", "status": "confirmed",
                          "modality": "required", "polarity": "positive", "evidence": text}],
            "clarification_topics": []}
    base = {"id": "r1", "statement": "Contact form", "category": "feature", "status": "confirmed",
            "modality": "required", "polarity": "positive",
            "evidence": [{"source_id": "sample", "quote": text, "start": 0, "end": len(text)}]}
    predicted = {"requirements": [base, {**base, "id": "r2", "statement": "Use Stripe"}],
                 "questions": [], "verification": {"coverage_findings": []}}
    result = evaluate([case], {"sample": predicted}, {"sample": {"r1": 0}})
    assert result["extraction_precision"] == 0.5
    assert result["extraction_recall"] == 1.0
    assert result["unsupported_confirmed_claim_rate"] == 0.5
    assert result["evidence_reference_validity"] == 1.0
    assert any(error.get("requirement") == "r2" for error in result["errors"])
