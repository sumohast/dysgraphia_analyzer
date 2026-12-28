"""
جمله‌های تمرین تایپ (Phase 6)

اولویت با استخراج از فایل‌های sources/ است (املای قابل‌اعتماد).
تولید با مدل زبانی فقط وقتی لازم می‌شود که منابع جملهٔ کافی نداشتند، و خروجی آن
قبل از نمایش با validate_generated بررسی می‌شود. کد نمی‌تواند درستیِ املا را تأیید کند؛
پس جمله‌های تولیدشده همیشه «نیازمند بازبینی معلم» برچسب می‌خورند.
"""

from __future__ import annotations

import re

from .normalizer import normalize
from .targets import is_letter

_PERSIAN = "\u0621-\u063a\u0641-\u064a\u067e\u0686\u0698\u06a9\u06af\u06cc\u06c0"
_ALLOWED_RE = re.compile(f"^[{_PERSIAN} \u200c]+$")
_SPLIT_RE = re.compile(r"[.؟?!؛;:\n]+")

MIN_WORDS, MAX_WORDS, MAX_CHARS = 3, 12, 90


# ---------- استخراج از منابع ----------

def _clean_markdown(text: str) -> str:
    lines, in_code = [], False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not line or line.startswith(("#", "|")) or set(line) <= set("-=*_ "):
            continue
        line = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line)   # لینک
        line = re.sub(r"^[\s>*+\-]+", "", line)                 # بولت و نقل‌قول
        line = re.sub(r"^[0-9۰-۹]+[.)\-]\s*", "", line)         # شماره‌گذاری
        line = re.sub(r"[*_`~]", "", line)
        lines.append(line)
    return "\n".join(lines)


def _prepare(sentence: str) -> str | None:
    s = normalize(sentence).replace("،", "").strip()
    s = re.sub(r" {2,}", " ", s)
    if not s or not _ALLOWED_RE.match(s) or len(s) > MAX_CHARS:
        return None
    n = len(s.split())
    return s if MIN_WORDS <= n <= MAX_WORDS else None


def _score(sentence: str, letters: set[str], pairs: list, words: set[str]) -> float:
    chars = [c for c in sentence if is_letter(c)]
    if not chars:
        return 0.0
    hits = sum(c in letters for c in chars)
    present = set(chars)
    score = hits / len(chars)
    score += 0.3 * sum(1 for w, r in pairs if w in present and r in present)  # هر دو حرفِ جفت‌اشتباه
    score += 0.3 * bool(words & set(sentence.split()))
    return score if (hits or words & set(sentence.split())) else 0.0


def extract_sentences(files: dict[str, str], letters: list[str], pairs: list | None = None,
                      words: list[str] | None = None, limit: int = 5) -> list[dict]:
    """جمله‌های مناسب را از متن منابع برمی‌گرداند: {text, source, score, generated: False}."""
    L, W, P = set(letters), set(words or []), pairs or []
    seen, found = set(), []
    for name, raw in files.items():
        for part in _SPLIT_RE.split(_clean_markdown(raw)):
            s = _prepare(part)
            if not s or s in seen:
                continue
            seen.add(s)
            sc = _score(s, L, P, W)
            if sc > 0:
                found.append({"text": s, "source": name, "score": round(sc, 2), "generated": False})
    found.sort(key=lambda x: (-x["score"], len(x["text"])))
    return found[:limit]


# ---------- تولید با مدل زبانی (فقط fallback) ----------

def build_generation_prompt(letters: list[str], pairs: list | None, n: int) -> str:
    pair_txt = "، ".join(f"«{w}» و «{r}»" for w, r in (pairs or []))
    return (
        f"{n} جمله کوتاه فارسی (هر کدام {MIN_WORDS + 1} تا ۹ کلمه) بنویس برای تمرین تایپ دانش‌آموز دبستانی.\n"
        f"حروف هدف: {'، '.join(letters)}. هر جمله باید حداقل دو بار از این حروف داشته باشد.\n"
        + (f"این جفت‌حروف را کنار هم تمرین بده تا تفاوتشان دیده شود: {pair_txt}.\n" if pair_txt else "")
        + "قواعد: کلمات ساده و پرکاربرد؛ املای کاملاً استاندارد؛ بدون علامت نگارشی، عدد و حروف لاتین؛ "
          "جمله‌ها از هم متفاوت باشند؛ از کلمات کم‌کاربرد یا دشوار استفاده نکن."
    )


def validate_generated(sentences: list[str], letters: list[str], limit: int = 5) -> tuple[list[dict], list[str]]:
    """جمله‌های تولیدشده را اعتبارسنجی می‌کند. -> (معتبرها، دلیل ردشدن‌ها)."""
    L, ok, rejected, seen = set(letters), [], [], set()
    for raw in sentences:
        s = _prepare((raw or "").strip(" .؟!؛،"))
        if not s:
            rejected.append("قالب نامعتبر (نویسه غیرفارسی یا طول نامناسب)")
        elif s in seen:
            rejected.append("تکراری")
        elif sum(ch in L for ch in s) < 2:
            rejected.append("تکرار کافی حروف هدف ندارد")
        else:
            seen.add(s)
            ok.append({"text": s, "source": "تولیدشده با AI", "score": None, "generated": True})
    return ok[:limit], rejected
