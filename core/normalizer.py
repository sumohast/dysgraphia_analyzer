"""
هستهٔ استانداردسازی متن فارسی (Phase 1)

اصل مهم: متن اصلی هرگز دور ریخته نمی‌شود. هر تابع، هم متن اصلی و هم نسخهٔ
استانداردشده را برمی‌گرداند تا تحلیل خطا (مثلاً خطای فاصله‌گذاری یا نیم‌فاصله)
روی متن واقعیِ دانش‌آموز انجام شود و مقایسه روی نسخهٔ استاندارد.

این ماژول هیچ وابستگی‌ای به AI یا FastAPI ندارد.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

ZWNJ = "\u200c"  # نیم‌فاصله

# ---------- جدول‌های تبدیل ----------

# حروف عربی -> فارسی
_CHAR_MAP = {
    "\u064a": "\u06cc",  # ي -> ی
    "\u0649": "\u06cc",  # ى -> ی
    "\u0643": "\u06a9",  # ك -> ک
    "\u06c0": "\u06c0",  # ۀ (فارسی است؛ دست نمی‌زنیم)
}

# ارقام عربی-هندی (٠-٩) و فارسی (۰-۹)
_ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"
_PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
_LATIN_DIGITS = "0123456789"

# اعراب و کشیده
# Preserve combining madda/hamza (U+0653–U+0655), which can distinguish
# letters, and the small waw/yeh letters in the Quranic range.
_DIACRITICS_RE = re.compile("[\u064b-\u0652\u0656-\u065f\u0670\u06d6-\u06dc\u06df-\u06e4\u06e7-\u06e8\u06ea-\u06ed]")
_TATWEEL = "\u0640"

# نویسه‌های کنترلی و جهت‌نما که دیده نمی‌شوند ولی تحلیل را خراب می‌کنند
_INVISIBLE_RE = re.compile(
    "[\u200b\u200d\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff\u00ad]"
)

# انواع فاصلهٔ افقی (NBSP و ...) به‌جز نیم‌فاصله و خط جدید
_HSPACE_RE = re.compile(r"[ \t\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]+")

# می/نمی + فاصله + کلمه  ->  می‌ + کلمه
_PERSIAN_LETTER = "\u0621-\u063a\u0641-\u064a\u067e\u0686\u0698\u06a9\u06af\u06cc"
_PREFIX_RE = re.compile(rf"(?<![{_PERSIAN_LETTER}])(ن?می) +(?=[{_PERSIAN_LETTER}])")
# کلمه + فاصله + ها/های/ی‌ها  ->  کلمه‌ها
_PLURAL_RE = re.compile(rf"(?<=[{_PERSIAN_LETTER}]) +(ها|های)(?![{_PERSIAN_LETTER}])")


# ---------- تنظیمات ----------

@dataclass(frozen=True)
class NormalizerOptions:
    unify_chars: bool = True          # ي/ى -> ی  و  ك -> ک
    remove_diacritics: bool = True    # اعراب
    remove_tatweel: bool = True       # کشیده «ـ»
    remove_invisible: bool = True     # RLM/LRM/BOM/ZWJ ...
    digits: str = "persian"           # "persian" | "latin" | "keep"
    collapse_whitespace: bool = True  # فاصله‌های تکراری -> یکی، strip
    clean_zwnj: bool = True           # نیم‌فاصلهٔ تکراری/کنار فاصله/ابتدا و انتها
    fix_zwnj_spacing: bool = False    # «می روم» -> «می‌روم»، «کتاب ها» -> «کتاب‌ها»


# پیش‌فرض: استانداردسازی کامل
DEFAULT_OPTIONS = NormalizerOptions()

# برای ارسال به تحلیل خطا: فقط حروف را یکسان می‌کند و فاصله‌گذاری
# دانش‌آموز را دست‌نخورده نگه می‌دارد (چون خود خطای فاصله‌گذاری قابل‌تشخیص است).
ANALYSIS_OPTIONS = NormalizerOptions(
    collapse_whitespace=False,
    clean_zwnj=False,
    fix_zwnj_spacing=False,
)


# ---------- خروجی ----------

@dataclass
class NormalizationResult:
    original_text: str
    normalized_text: str
    changes: dict[str, int] = field(default_factory=dict)

    @property
    def changed(self) -> bool:
        return self.original_text != self.normalized_text

    def to_dict(self) -> dict:
        return {
            "original_text": self.original_text,
            "normalized_text": self.normalized_text,
            "changes": self.changes,
            "changed": self.changed,
        }


# ---------- پیاده‌سازی ----------

def _count_and_replace(text: str, mapping: dict[str, str]) -> tuple[str, int]:
    count = 0
    for src, dst in mapping.items():
        if src == dst:
            continue
        n = text.count(src)
        if n:
            count += n
            text = text.replace(src, dst)
    return text, count


def normalize_text(text: str, options: NormalizerOptions = DEFAULT_OPTIONS) -> NormalizationResult:
    """متن را استاندارد می‌کند و علاوه بر نتیجه، آمار تغییرات را برمی‌گرداند."""
    original = text or ""
    t = original
    changes: dict[str, int] = {}

    def record(key: str, n: int) -> None:
        if n:
            changes[key] = changes.get(key, 0) + n

    # 1) یونیکد: NFKC شکل‌های نمایشی عربی (مثل «ﻻ» یا «ﮐ») را به حرف عادی تبدیل می‌کند
    nfkc = unicodedata.normalize("NFKC", t)
    if nfkc != t:
        record("unicode_nfkc", sum(1 for a, b in zip(t, nfkc) if a != b) or 1)
        t = nfkc

    # 2) نویسه‌های نامرئی
    if options.remove_invisible:
        t, n = _INVISIBLE_RE.subn("", t)
        record("invisible_chars_removed", n)

    # 3) یکسان‌سازی حروف
    if options.unify_chars:
        t, n = _count_and_replace(t, _CHAR_MAP)
        record("arabic_letters_unified", n)

    # 4) کشیده و اعراب
    if options.remove_tatweel:
        record("tatweel_removed", t.count(_TATWEEL))
        t = t.replace(_TATWEEL, "")
    if options.remove_diacritics:
        t, n = _DIACRITICS_RE.subn("", t)
        record("diacritics_removed", n)

    # 5) ارقام
    if options.digits == "persian":
        table = str.maketrans(_ARABIC_DIGITS + _LATIN_DIGITS, _PERSIAN_DIGITS * 2)
        new = t.translate(table)
        record("digits_converted", sum(1 for a, b in zip(t, new) if a != b))
        t = new
    elif options.digits == "latin":
        table = str.maketrans(_ARABIC_DIGITS + _PERSIAN_DIGITS, _LATIN_DIGITS * 2)
        new = t.translate(table)
        record("digits_converted", sum(1 for a, b in zip(t, new) if a != b))
        t = new

    # 6) خط جدید یکنواخت
    t = t.replace("\r\n", "\n").replace("\r", "\n")

    # 7) نیم‌فاصله
    if options.clean_zwnj:
        before = t
        t = re.sub(f"{ZWNJ}{{2,}}", ZWNJ, t)               # تکراری
        t = re.sub(f"{ZWNJ}+(?=[ \n])|(?<=[ \n]){ZWNJ}+", "", t)  # کنار فاصله
        t = re.sub(f"^{ZWNJ}+|{ZWNJ}+$", "", t)            # ابتدا و انتها
        t = re.sub(rf"(?m)^{ZWNJ}+|{ZWNJ}+$", "", t)       # ابتدا و انتهای هر خط
        record("zwnj_cleaned", len(before) - len(t))

    # 8) فاصله‌ها
    if options.collapse_whitespace:
        before = t
        t = _HSPACE_RE.sub(" ", t)
        t = "\n".join(line.strip() for line in t.split("\n"))
        t = re.sub(r"\n{3,}", "\n\n", t).strip()
        record("whitespace_collapsed", len(before) - len(t))
    else:
        # فاصله‌های غیراستاندارد (NBSP و ...) را فقط به فاصلهٔ معمولی تبدیل کن
        new = re.sub(r"[\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]", " ", t)
        record("nonstandard_spaces_converted", sum(1 for a, b in zip(t, new) if a != b))
        t = new.strip()

    # 9) سیاست نیم‌فاصله (اختیاری)
    if options.fix_zwnj_spacing:
        t, n1 = _PREFIX_RE.subn(rf"\1{ZWNJ}", t)
        t, n2 = _PLURAL_RE.subn(rf"{ZWNJ}\1", t)
        record("zwnj_spacing_fixed", n1 + n2)

    return NormalizationResult(original_text=original, normalized_text=t, changes=changes)


def normalize(text: str, options: NormalizerOptions = DEFAULT_OPTIONS) -> str:
    """میان‌بر: فقط متن استانداردشده را برمی‌گرداند."""
    return normalize_text(text, options).normalized_text
