"""
گزارش توصیفی اثربخشی تمرین‌ها (Phase 6b)

این ماژول «ادعای اثر» نمی‌کند. بدون گروه کنترل نمی‌توان تغییر را به تمرین نسبت داد؛
فقط نشان می‌دهد نرخ خطای هدف در نوشتن آزاد، قبل و بعد از اولین تمرین چگونه بوده و
نرخ خطا در خود تمرین‌ها چه روندی داشته است. محدودیت‌ها همیشه همراه خروجی می‌آیند.
"""

from __future__ import annotations

from statistics import mean

from .analytics import _slope

EFFECT_THRESHOLD = 0.25  # تغییر نسبی کمتر از ۲۵٪ = بدون تغییر محسوس (نمونه‌ها کوچک‌اند)
MIN_GROUP = 2            # حداقل جلسهٔ نوشتن آزاد قبل و بعد از اولین تمرین
MIN_OPPS = 3             # حداقل «فرصت خطا» در یک تمرین برای محاسبهٔ نرخ
MIN_PRACTICE_FOR_TREND = 3

CAVEATS = [
    "بدون گروه کنترل نمی‌توان تغییر را به تمرین نسبت داد؛ این گزارش فقط توصیفی است.",
    "بازگشت به میانگین: اهداف چون در جلسه‌های قبلی خطای زیاد داشتند انتخاب شده‌اند و ممکن است حتی بدون تمرین هم کمتر شوند.",
    "متن‌ها و موضوع‌های جلسه‌ها متفاوت است و با تعداد جلسهٔ کم، نرخ‌ها ناپایدارند.",
    "آشنایی با برنامه و تمرین کلی تایپ هم می‌تواند خطا را کم کند.",
    "این گزارش تشخیص یا ارزیابی بالینی نیست.",
]


# ---------- ثبت جلسهٔ تمرین ----------

def target_word_stats(records, ref_words: list[str], letters: list[str]) -> tuple[int, int]:
    """(خطاهای مربوط به حروف هدف، تعداد «فرصت‌ها» = کلمه‌های مرجع که حرف هدف دارند)."""
    L = set(letters)
    opps = sum(1 for w in ref_words if set(w) & L)
    errs = sum(1 for r in records if set(r.correct or r.written) & L)
    return errs, opps


def build_practice_record(records, stats: dict, ref_word_count: int, typed_words: int,
                          targets: dict, target_errors: int, target_opps: int) -> dict:
    return {
        "words": ref_word_count,
        "total_errors": stats.get("total_errors"),
        "error_rate": stats.get("error_rate"),
        "by_type": stats.get("by_type") or {},
        "errors": [{"written": r.written, "correct": r.correct, "type": r.type,
                    "confusion": r.confusion} for r in records],
        "meta": {
            "letters": targets.get("letters", []),
            "pairs": [f"{w}>{c}" for w, c in targets.get("pairs", [])],
            "target_errors": target_errors,
            "target_opportunities": target_opps,
            "typed_words": typed_words,
        },
    }


# ---------- تحلیل ----------

def _is_target(err: dict, pairs: set[str], letters: set[str]) -> bool:
    if pairs:
        return err.get("confusion") in pairs
    return bool(set(err.get("correct") or "") & letters)


def _group(sessions: list[dict], pairs: set[str], letters: set[str]) -> dict | None:
    words = sum(s.get("words") or 0 for s in sessions)
    if not words:
        return None
    total = sum(len(s.get("errors") or []) for s in sessions)
    target = sum(1 for s in sessions for e in s.get("errors") or [] if _is_target(e, pairs, letters))
    return {"sessions": len(sessions), "words": words,
            "target_per100": round(target / words * 100, 2),
            "other_per100": round(max(total - target, 0) / words * 100, 2)}


def _change(before: float, after: float) -> dict:
    if before == 0:
        return {"pct": None, "direction": "flat" if after == 0 else "up"}
    rel = (after - before) / before
    direction = "flat" if abs(rel) < EFFECT_THRESHOLD else ("up" if rel > 0 else "down")
    return {"pct": round(rel * 100), "direction": direction}


def practice_series(practice: list[dict]) -> list[dict]:
    out = []
    for s in practice:
        m = s.get("meta") or {}
        opps = m.get("target_opportunities") or 0
        rate = round(m.get("target_errors", 0) / opps, 3) if opps >= MIN_OPPS else None
        out.append({"created_at": s.get("created_at"), "target_error_rate": rate,
                    "accuracy": None if s.get("error_rate") is None else round(1 - min(1, s["error_rate"]), 3)})
    return out


def effectiveness(free: list[dict], practice: list[dict]) -> dict:
    base = {"practice_sessions": len(practice), "caveats": CAVEATS,
            "practice_series": practice_series(practice), "practice_trend": None,
            "before": None, "after": None, "target_change": None, "other_change": None}
    if not practice:
        return {**base, "status": "no_practice"}

    # روند نرخ خطای هدف در خود تمرین‌ها
    rates = [p["target_error_rate"] for p in base["practice_series"] if p["target_error_rate"] is not None]
    if len(rates) >= MIN_PRACTICE_FOR_TREND:
        m = mean(rates)
        rel = _slope(rates) * (len(rates) - 1) / m if m else 0.0
        base["practice_trend"] = {"n": len(rates), "first": rates[0], "last": rates[-1],
                                  "direction": "flat" if abs(rel) < EFFECT_THRESHOLD else ("up" if rel > 0 else "down")}

    first = practice[0]
    t0 = first["created_at"]
    meta = first.get("meta") or {}
    pairs, letters = set(meta.get("pairs") or []), set(meta.get("letters") or [])
    before = [s for s in free if s["created_at"] < t0]
    after = [s for s in free if s["created_at"] > t0]
    gb, ga = _group(before, pairs, letters), _group(after, pairs, letters)
    base["counts"] = {"before": len(before), "after": len(after), "needed": MIN_GROUP}
    if len(before) < MIN_GROUP or len(after) < MIN_GROUP or not gb or not ga:
        return {**base, "status": "insufficient"}
    return {**base, "status": "ok", "before": gb, "after": ga,
            "target_change": _change(gb["target_per100"], ga["target_per100"]),
            "other_change": _change(gb["other_per100"], ga["other_per100"])}
