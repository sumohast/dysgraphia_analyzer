import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.error_analyzer import (  # noqa: E402
    DOTS, HOMOPHONE, INSERTION, OMISSION, OTHER, REVERSAL, SPACING,
    SUBSTITUTION, TRANSPOSITION, classify_pair, compare_texts, summarize,
)


def t(w, c):
    return classify_pair(w, c).type


def test_identical_returns_none():
    assert classify_pair("کتاب", "کتاب") is None
    assert classify_pair("كتاب", "کتاب") is None  # فقط تفاوت صفحه‌کلید


def test_omission():
    r = classify_pair("کتب", "کتاب")
    assert r.type == OMISSION and "ا" in r.detail


def test_insertion_and_repetition():
    assert t("کتتاب", "کتاب") == INSERTION
    assert "تکرار" in classify_pair("کتتاب", "کتاب").detail
    assert t("کتامب", "کتاب") == INSERTION


def test_homophone():
    assert t("سمر", "ثمر") == HOMOPHONE
    assert t("غلب", "قلب") == HOMOPHONE
    assert t("زمان", "ذمان") == HOMOPHONE


def test_dots():
    assert t("پاب", "باب") == DOTS
    assert t("شیر", "سیر") == DOTS
    assert t("خانه", "حانه") == DOTS


def test_plain_substitution():
    assert t("کتاب", "کتام") == SUBSTITUTION


def test_transposition():
    r = classify_pair("کتبا", "کتاب")
    assert r.type == TRANSPOSITION


def test_reversal():
    assert t("باتک", "کتاب") == REVERSAL


def test_spacing():
    assert t("می روم", "می\u200cروم") == SPACING
    assert "جایگزین" in classify_pair("می روم", "می\u200cروم").detail
    assert t("میروم", "می\u200cروم") == SPACING
    assert t("کتاب ها", "کتابها") == SPACING


def test_other():
    assert t("کتبی", "کتاب") == OTHER or t("کتبی", "کتاب") in {SUBSTITUTION, OTHER}
    assert t("xyz", "کتاب") == OTHER


def test_compare_texts():
    recs = compare_texts("من به مدرصه رفتم", "من به مدرسه رفتم")
    assert len(recs) == 1 and recs[0].written == "مدرصه"
    recs = compare_texts("من مدرسه رفتم", "من به مدرسه رفتم")
    assert recs[0].type == OMISSION and recs[0].correct == "به"
    recs = compare_texts("من به به مدرسه رفتم", "من به مدرسه رفتم")
    assert recs[0].type == INSERTION


def test_compare_split_and_join_are_spacing_errors():
    for written, reference in [
        ("من می روم خانه", "من می‌روم خانه"),
        ("کتابها روی میز", "کتاب ها روی میز"),
        ("من می‌ روم", "من می‌روم"),
    ]:
        records = compare_texts(written, reference)
        assert len(records) == 1
        assert records[0].type == SPACING


def test_summarize():
    recs = [classify_pair("سمر", "ثمر"), classify_pair("صمر", "ثمر"), classify_pair("کتب", "کتاب")]
    s = summarize(recs, 10)
    assert s["total_errors"] == 3 and s["error_rate"] == 0.3 and s["accuracy"] == 0.7
    assert s["by_type"][HOMOPHONE] == 2
    assert summarize([], 0)["error_rate"] is None
