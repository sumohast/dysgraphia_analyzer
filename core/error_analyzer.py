"""
موتور تحلیل خطا (Phase 2)

ورودی: جفت «نوشتهٔ دانش‌آموز ← شکل صحیح» (از Gemini یا از متن مرجع)
خروجی: نوع خطا به‌صورت قطعی (بدون AI)، جزئیات و آمار.

انواع خطا (هم‌راستا با برچسب‌های System Prompt):
حذف، اضافه، جایگزینی، حروف هم‌شکل، حروف هم‌آوا، فاصله‌گذاری،
نقطه‌گذاری حروف، وارونه‌نویسی، جابه‌جایی حروف، سایر
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
import re

from .normalizer import ANALYSIS_OPTIONS, ZWNJ, normalize

OMISSION = "حذف"
INSERTION = "اضافه"
SUBSTITUTION = "جایگزینی"
SHAPE = "حروف هم‌شکل"
HOMOPHONE = "حروف هم‌آوا"
SPACING = "فاصله‌گذاری"
DOTS = "نقطه‌گذاری حروف"
REVERSAL = "وارونه‌نویسی"
TRANSPOSITION = "جابه‌جایی حروف"
OTHER = "سایر"

ERROR_TYPES = [OMISSION, INSERTION, SUBSTITUTION, SHAPE, HOMOPHONE, SPACING,
               DOTS, REVERSAL, TRANSPOSITION, OTHER]

# حروفی که فقط در تعداد/جای نقطه فرق دارند
_DOT_GROUPS = ["بپتثنی", "جچحخ", "دذ", "رزژ", "سش", "صض", "طظ", "عغ", "فق"]
# حروف هم‌آوا در فارسی
_HOMOPHONE_GROUPS = ["ثسص", "زذضظ", "تط", "حه", "غق", "عا"]
# حروف هم‌شکلِ غیرنقطه‌ای (تقریبی)
_SHAPE_GROUPS = ["کگ", "در", "وف", "نل"]


def _same_group(a: str, b: str, groups: list[str]) -> bool:
    return any(a in g and b in g for g in groups)


def _strip_space(s: str) -> str:
    return re.sub(r"[\s\u200c]+", "", s)


@dataclass
class ErrorRecord:
    written: str
    correct: str
    type: str
    detail: str = ""
    level: str = "word"                      # word | text
    ops: list[dict] = field(default_factory=list)

    @property
    def confusion(self) -> str | None:
        """الگوی جایگزینی تک‌حرفی به شکل «نوشته>صحیح»؛ مثلاً «ص>س»."""
        if len(self.ops) == 1:
            o = self.ops[0]
            if o["op"] == "replace" and len(o["written"]) == 1 and len(o["correct"]) == 1:
                return f"{o['written']}>{o['correct']}"
        return None

    def to_dict(self) -> dict:
        return {"written": self.written, "correct": self.correct, "type": self.type,
                "detail": self.detail, "level": self.level, "ops": self.ops,
                "confusion": self.confusion}


def _classify_substitution(w: str, c: str) -> tuple[str, str]:
    if _same_group(w, c, _HOMOPHONE_GROUPS):
        return HOMOPHONE, f"«{w}» به‌جای «{c}»"
    if _same_group(w, c, _DOT_GROUPS):
        return DOTS, f"«{w}» به‌جای «{c}»"
    if _same_group(w, c, _SHAPE_GROUPS):
        return SHAPE, f"«{w}» به‌جای «{c}»"
    return SUBSTITUTION, f"«{w}» به‌جای «{c}»"


def _spacing_detail(w: str, c: str) -> str:
    if ZWNJ in c and ZWNJ not in w:
        return "نیم‌فاصله با فاصله جایگزین شده" if " " in w else "نیم‌فاصله جا افتاده"
    if ZWNJ in w and ZWNJ not in c:
        return "نیم‌فاصلهٔ اضافه"
    if w.count(" ") > c.count(" "):
        return "فاصلهٔ اضافه"
    return "فاصله جا افتاده"


def classify_pair(written: str, correct: str) -> ErrorRecord | None:
    """نوع خطا را برای یک جفت (نوشته‌شده، صحیح) تعیین می‌کند. اگر یکسان باشند None."""
    w = normalize(written or "", ANALYSIS_OPTIONS)
    c = normalize(correct or "", ANALYSIS_OPTIONS)
    if w == c:
        return None

    # 1) فاصله‌گذاری
    if _strip_space(w) == _strip_space(c):
        return ErrorRecord(w, c, SPACING, _spacing_detail(w, c))

    # 2) وارونه‌نویسی (کل کلمه)
    if len(c) >= 3 and w == c[::-1]:
        return ErrorRecord(w, c, REVERSAL, "حروف کلمه برعکس نوشته شده")

    # 3) جابه‌جایی دو حرف مجاور
    if len(w) == len(c):
        diff = [i for i in range(len(w)) if w[i] != c[i]]
        if len(diff) == 2 and diff[1] == diff[0] + 1 and w[diff[0]] == c[diff[1]] and w[diff[1]] == c[diff[0]]:
            return ErrorRecord(w, c, TRANSPOSITION, f"«{w[diff[0]]}» و «{w[diff[1]]}» جابه‌جا شده‌اند")

    # 4) ویرایش‌های حرفی
    ops = [o for o in SequenceMatcher(None, w, c, autojunk=False).get_opcodes() if o[0] != "equal"]
    op_list = [{"op": t, "written": w[i1:i2], "correct": c[j1:j2]} for t, i1, i2, j1, j2 in ops]

    if len(ops) == 1:
        tag, i1, i2, j1, j2 = ops[0]
        if tag == "insert":  # در صحیح هست، دانش‌آموز ننوشته
            return ErrorRecord(w, c, OMISSION, f"«{c[j1:j2]}» جا افتاده", ops=op_list)
        if tag == "delete":  # دانش‌آموز اضافه نوشته
            extra = w[i1:i2]
            rep = (i1 > 0 and w[i1 - 1] == extra[0]) or (i2 < len(w) and w[i2] == extra[-1])
            return ErrorRecord(w, c, INSERTION,
                               f"«{extra}» تکرار شده" if rep else f"«{extra}» اضافه است", ops=op_list)
        if tag == "replace" and (i2 - i1) == 1 and (j2 - j1) == 1:
            t, d = _classify_substitution(w[i1], c[j1])
            return ErrorRecord(w, c, t, d, ops=op_list)

    return ErrorRecord(w, c, OTHER, "ترکیبی از چند تغییر", ops=op_list)


def compare_texts(written: str, reference: str) -> list[ErrorRecord]:
    """مقایسهٔ کلمه‌به‌کلمهٔ متن نوشته‌شده با متن مرجع (برای حالت دیکته)."""
    w_words = normalize(written, ANALYSIS_OPTIONS).split()
    r_words = normalize(reference, ANALYSIS_OPTIONS).split()
    records: list[ErrorRecord] = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, w_words, r_words, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        ws, rs = w_words[i1:i2], r_words[j1:j2]
        # A split or join changes the number of whitespace-delimited tokens.
        # Compare the entire aligned span before pairing individual words.
        if ws and rs and _strip_space(" ".join(ws)) == _strip_space(" ".join(rs)):
            rec = classify_pair(" ".join(ws), " ".join(rs))
            if rec:
                records.append(rec)
            continue
        paired = min(len(ws), len(rs)) if tag == "replace" else 0
        for k in range(paired):
            rec = classify_pair(ws[k], rs[k])
            if rec:
                records.append(rec)
        for extra in ws[paired:]:
            records.append(ErrorRecord(extra, "", INSERTION, "کلمهٔ اضافه"))
        for missing in rs[paired:]:
            records.append(ErrorRecord("", missing, OMISSION, "کلمه جا افتاده"))
    return records


def summarize(records: list[ErrorRecord], word_count: int) -> dict:
    """آمار خطاها: تعداد به تفکیک نوع، نرخ خطا، دقت و پرتکرارترین الگوها."""
    by_type = Counter(r.type for r in records)
    confusions = Counter(
        (r.ops[0]["written"], r.ops[0]["correct"])
        for r in records
        if len(r.ops) == 1 and r.type in {SUBSTITUTION, SHAPE, HOMOPHONE, DOTS}
    )
    total = len(records)
    rate = round(total / word_count, 3) if word_count else None
    return {
        "total_errors": total,
        "by_type": dict(by_type),
        "error_rate": rate,
        "accuracy": round(1 - min(1.0, rate), 3) if rate is not None else None,
        "top_confusions": [{"written": a, "correct": b, "count": n}
                           for (a, b), n in confusions.most_common(5)],
    }
