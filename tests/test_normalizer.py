import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.normalizer import (  # noqa: E402
    ANALYSIS_OPTIONS,
    ZWNJ,
    NormalizerOptions,
    normalize,
    normalize_text,
)


def test_arabic_yeh_and_kaf():
    assert normalize("كتاب") == "کتاب"
    assert normalize("ي") == "ی"
    assert normalize("ك") == "ک"
    assert normalize("علي") == "علی"
    assert normalize("مي\u200cروم") == "می\u200cروم"


def test_whitespace_collapse_and_strip():
    assert normalize("  سلام   دنیا  ") == "سلام دنیا"
    assert normalize("سلام\u00a0\u00a0دنیا") == "سلام دنیا"
    assert normalize("a\r\n\r\n\r\n\r\nb") == "a\n\nb"


def test_zwnj_cleanup():
    assert normalize(f"می{ZWNJ}{ZWNJ}روم") == f"می{ZWNJ}روم"
    assert normalize(f"سلام{ZWNJ} دنیا") == "سلام دنیا"
    assert normalize(f"{ZWNJ}سلام{ZWNJ}") == "سلام"


def test_zwnj_spacing_policy_is_optional():
    text = "من می روم و کتاب ها را نمی خوانم"
    assert normalize(text) == text  # پیش‌فرض: دست نمی‌زند
    fixed = normalize(text, NormalizerOptions(fix_zwnj_spacing=True))
    assert fixed == f"من می{ZWNJ}روم و کتاب{ZWNJ}ها را نمی{ZWNJ}خوانم"


def test_prefix_policy_does_not_touch_inside_words():
    opts = NormalizerOptions(fix_zwnj_spacing=True)
    assert normalize("امیر رفت", opts) == "امیر رفت"
    assert normalize("می", opts) == "می"


def test_digits():
    assert normalize("١٢٣ 456") == "۱۲۳ ۴۵۶"
    assert normalize("۱۲۳", NormalizerOptions(digits="latin")) == "123"
    assert normalize("123", NormalizerOptions(digits="keep")) == "123"


def test_diacritics_tatweel_invisible():
    assert normalize("سَلام") == "سلام"
    assert normalize("سلـــام") == "سلام"
    assert normalize("سلام\u200f") == "سلام"


def test_combining_hamza_and_small_letters_are_preserved():
    assert normalize("ه\u0654") != normalize("ه")
    assert normalize("\u06e5\u06e6") == "\u06e5\u06e6"


def test_presentation_forms():
    assert normalize("\ufedf\ufe8e") == "لا"


def test_original_is_preserved():
    r = normalize_text("  كتاب  ")
    assert r.original_text == "  كتاب  "
    assert r.normalized_text == "کتاب"
    assert r.changed
    assert r.changes["arabic_letters_unified"] == 1


def test_analysis_options_keep_spacing_errors():
    r = normalize_text("من  می روم", ANALYSIS_OPTIONS)
    assert r.normalized_text == "من  می روم"  # فاصلهٔ دوتایی حفظ می‌شود


def test_empty_and_none():
    assert normalize("") == ""
    assert normalize(None) == ""  # type: ignore[arg-type]


def test_idempotent():
    s = "  كتاب ها ي  من\u200c\u200c "
    once = normalize(s)
    assert normalize(once) == once
