"""
اهداف تمرین شخصی‌سازی‌شده (Phase 6)

از الگوهای تکراری و کلیدهای ضعیف چند جلسه، «حروف هدف» را درمی‌آورد.
اصل: فقط الگویی که شواهد تکراری دارد هدف می‌شود (نه یک اتفاق تصادفی در یک جلسه).
"""

from __future__ import annotations

import re

MIN_SESSIONS = 2
HM_MIN = 5            # حداقل دفعات زدن یک کلید برای قضاوت دربارهٔ آن
WEAK_KEY_RATE = 0.25  # حداقل نرخ پاک‌شدن برای «کلید ضعیف»
MAX_LETTERS = 5

_LETTER_RE = re.compile("[\u0621-\u063a\u0641-\u064a\u067e\u0686\u0698\u06a9\u06af\u06cc\u06c0]")

# چیدمان استاندارد کیبورد فارسی: کد کلید فیزیکی -> حرف
KEY_TO_LETTER = {
    "KeyQ": "ض", "KeyW": "ص", "KeyE": "ث", "KeyR": "ق", "KeyT": "ف", "KeyY": "غ", "KeyU": "ع",
    "KeyI": "ه", "KeyO": "خ", "KeyP": "ح", "BracketLeft": "ج", "BracketRight": "چ",
    "KeyA": "ش", "KeyS": "س", "KeyD": "ی", "KeyF": "ب", "KeyG": "ل", "KeyH": "ا", "KeyJ": "ت",
    "KeyK": "ن", "KeyL": "م", "Semicolon": "ک", "Quote": "گ",
    "KeyZ": "ظ", "KeyX": "ط", "KeyC": "ز", "KeyV": "ر", "KeyB": "ذ", "KeyN": "د", "KeyM": "پ",
    "Comma": "و",
}

INSUFFICIENT_MESSAGE = ("برای ساخت تمرین شخصی‌سازی‌شده حداقل ۲ جلسه با یک الگوی تکراری لازم است. "
                        "چند جلسهٔ دیگر با همین کد انجام بده.")


def is_letter(ch: str) -> bool:
    return bool(ch) and len(ch) == 1 and bool(_LETTER_RE.match(ch))


def build_targets(summary: dict) -> dict:
    """summary = خروجی summarize_student. حروف، جفت‌ها و کلمه‌های هدف را برمی‌گرداند."""
    empty = {"sufficient": False, "letters": [], "pairs": [], "words": [], "reasons": [],
             "message": INSUFFICIENT_MESSAGE}
    if summary.get("session_count", 0) < MIN_SESSIONS:
        return empty

    letters: list[str] = []
    pairs: list[list[str]] = []
    reasons: list[dict] = []

    def add_letter(ch: str) -> None:
        if is_letter(ch) and ch not in letters and len(letters) < MAX_LETTERS:
            letters.append(ch)

    # 1) الگوهای جایگزینی تکراری (قوی‌ترین شواهد)
    for c in (summary.get("patterns", {}).get("confusions") or [])[:3]:
        w, r = c["written"], c["correct"]
        if not (is_letter(w) and is_letter(r)):
            continue
        add_letter(r)
        add_letter(w)
        pairs.append([w, r])
        reasons.append({"kind": "confusion", "letters": [w, r],
                        "text": f"«{w}» به‌جای «{r}» در {c['sessions']} جلسه ({c['count']} بار) دیده شده است."})

    # 2) کلیدهای پرپاک‌شده
    weak = []
    for code, k in (summary.get("key_totals") or {}).items():
        letter = KEY_TO_LETTER.get(code)
        if not letter or k.get("n", 0) < HM_MIN:
            continue
        rate = k["fixed"] / k["n"]
        if rate >= WEAK_KEY_RATE:
            weak.append((rate, k["n"], letter))
    for rate, n, letter in sorted(weak, reverse=True)[:3]:
        if letter in letters or len(letters) >= MAX_LETTERS:
            continue
        add_letter(letter)
        reasons.append({"kind": "weak_key", "letters": [letter],
                        "text": f"حدود {round(rate * 100)}٪ دفعات زدن «{letter}» بعداً پاک شده ({n} بار زده شده)؛ "
                                "این عدد اصلاح عمدی را هم شامل می‌شود."})

    words = [w["correct"] for w in (summary.get("patterns", {}).get("words") or [])[:3]]
    if not letters and not words:
        return empty
    return {"sufficient": True, "letters": letters, "pairs": pairs, "words": words,
            "reasons": reasons, "message": ""}
