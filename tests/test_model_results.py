from core.model_results import verified_errors


def test_only_whole_text_grounded_proposals_are_counted():
    proposals = [
        {"written": "كتاب", "correct": "کتاب", "type": "x"},
        {"written": "کت", "correct": "کف", "type": "x"},
        {"written": "مدرصه", "correct": "مدرسه", "type": "x"},
        {"written": "مدرصه", "correct": "مدرسه", "type": "x"},
        {"written": "غایب", "correct": "قایب", "type": "x"},
    ]
    result = verified_errors("كتاب مدرصه، تمام", proposals)
    assert len(result) == 1
    assert result[0][0]["written"] == "مدرصه"
    assert result[0][0]["found_in_text"] is True


def test_repeated_words_allow_multiple_occurrences():
    proposal = {"written": "کتب", "correct": "کتاب", "type": "x"}
    assert len(verified_errors("کتب کتب", [proposal] * 3)) == 2
