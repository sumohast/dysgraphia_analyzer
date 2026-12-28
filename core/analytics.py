"""
موتور تحلیل چندجلسه‌ای (Phase 4)

روند پیشرفت، الگوهای خطای تکراری و توزیع نوع خطا را از جلسه‌های ذخیره‌شده درمی‌آورد.
خروجی‌ها توصیفی‌اند؛ با تعداد جلسهٔ کم یا متن‌های متفاوت، نتیجه‌گیری قطعی نمی‌شود کرد.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from statistics import mean

MIN_SESSIONS_FOR_TREND = 3
STABLE_THRESHOLD = 0.10  # تغییر نسبی کمتر از ۱۰٪ = تقریباً ثابت

CAVEAT = ("این تحلیل فقط الگوهای توصیفی را نشان می‌دهد و تشخیص پزشکی نیست. "
          "متن‌ها و شرایط جلسه‌ها متفاوت است؛ با تعداد جلسهٔ کم نتیجه‌گیری قطعی نکنید.")

# متریک: (بهتر = بالاتر؟ ، جلسه‌های چسباندن‌شده کنار گذاشته شوند؟)
# None = قضاوت ارزشی نداریم (مثلاً نرخ اصلاح کمتر لزوماً بهتر نیست) و فقط «افزایش/کاهش» گزارش می‌شود.
METRICS = {
    "wpm": (True, True),
    "active_wpm": (True, True),
    "error_rate": (False, False),
    "correction_rate": (None, True),
}


def build_session_record(stats: dict, typing: dict, error_stats: dict, errors: list[dict],
                         created_at: str | None = None) -> dict:
    """از خروجی تحلیل یک جلسه، رکورد فشردهٔ قابل‌ذخیره می‌سازد (بدون متن خام)."""
    c = (typing or {}).get("corrections") or {}
    p = (typing or {}).get("pauses") or {}
    rec = {
        "words": stats.get("words"), "sentences": stats.get("sentences"), "seconds": stats.get("seconds"),
        "wpm": stats.get("wpm"), "active_wpm": (typing or {}).get("active_wpm"),
        "total_errors": error_stats.get("total_errors"), "error_rate": error_stats.get("error_rate"),
        "correction_rate": c.get("correction_rate"),
        "pause_count": p.get("count"), "longest_pause": p.get("longest_seconds"),
        "paste": bool((typing or {}).get("paste_events")),
        "keys": (typing or {}).get("keys") or {},
        "by_type": error_stats.get("by_type") or {},
        "errors": [{"written": e.get("written"), "correct": e.get("correct"),
                    "type": e.get("type"), "confusion": e.get("confusion")} for e in errors],
    }
    if created_at:
        rec["created_at"] = created_at
    return rec


def _slope(ys: list[float]) -> float:
    n = len(ys)
    xs = range(n)
    mx, my = (n - 1) / 2, mean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else 0.0


def progress(sessions: list[dict]) -> dict:
    out = {}
    for name, (higher_better, skip_paste) in METRICS.items():
        ys = [s[name] for s in sessions
              if s.get(name) is not None and not (skip_paste and s.get("paste"))]
        entry = {"n": len(ys), "first": ys[0] if ys else None, "last": ys[-1] if ys else None,
                 "mean": round(mean(ys), 3) if ys else None}
        if len(ys) < MIN_SESSIONS_FOR_TREND:
            entry.update(direction=None, assessment="insufficient", change_pct=None)
        else:
            m = mean(ys)
            change = _slope(ys) * (len(ys) - 1)  # تغییر کل خط روند
            rel = change / m if m else (0.0 if change == 0 else 1.0)
            if abs(rel) < STABLE_THRESHOLD:
                direction, assessment = "flat", "stable"
            else:
                direction = "up" if rel > 0 else "down"
                if higher_better is None:
                    assessment = "increasing" if direction == "up" else "decreasing"
                else:
                    better = (direction == "up") == higher_better
                    assessment = "improving" if better else "worsening"
            entry.update(direction=direction, assessment=assessment, change_pct=round(rel * 100))
        out[name] = entry
    return out


def recurring_patterns(sessions: list[dict], min_sessions: int = 2, top: int = 5) -> dict:
    """خطاها و الگوهای جایگزینی که در چند جلسهٔ مختلف تکرار شده‌اند."""
    word_sessions: dict[tuple, set] = defaultdict(set)
    word_count: Counter = Counter()
    conf_sessions: dict[str, set] = defaultdict(set)
    conf_count: Counter = Counter()
    for i, s in enumerate(sessions):
        for e in s.get("errors") or []:
            if e.get("written") and e.get("correct"):
                k = (e["written"], e["correct"])
                word_sessions[k].add(i)
                word_count[k] += 1
            if e.get("confusion"):
                conf_sessions[e["confusion"]].add(i)
                conf_count[e["confusion"]] += 1

    def pick(sess, cnt):
        keys = [k for k, v in sess.items() if len(v) >= min_sessions]
        keys.sort(key=lambda k: (-len(sess[k]), -cnt[k]))
        return [(k, len(sess[k]), cnt[k]) for k in keys[:top]]

    return {
        "words": [{"written": k[0], "correct": k[1], "sessions": ns, "count": n}
                  for k, ns, n in pick(word_sessions, word_count)],
        "confusions": [{"pattern": k, "written": k.split(">")[0], "correct": k.split(">")[1],
                        "sessions": ns, "count": n}
                       for k, ns, n in pick(conf_sessions, conf_count)],
    }


def type_distribution(sessions: list[dict]) -> dict:
    total: Counter = Counter()
    for s in sessions:
        total.update(s.get("by_type") or {})
    n = sum(total.values())
    return {"counts": dict(total),
            "shares": {k: round(v / n, 3) for k, v in total.items()} if n else {}}


def aggregate_keys(sessions: list[dict]) -> dict:
    """جمع تجمعی آمار کلیدها در همهٔ جلسه‌ها."""
    total: dict[str, dict] = {}
    for s in sessions:
        for code, k in (s.get("keys") or {}).items():
            t = total.setdefault(code, {"n": 0, "fixed": 0, "gap_sum": 0.0, "gap_n": 0})
            for f in ("n", "fixed", "gap_sum", "gap_n"):
                t[f] += k.get(f, 0)
    return total


def summarize_student(sessions: list[dict]) -> dict:
    light_keys = ["id", "created_at", "words", "seconds", "wpm", "active_wpm", "total_errors",
                  "error_rate", "correction_rate", "pause_count", "paste"]
    return {
        "session_count": len(sessions),
        "sessions": [{k: s.get(k) for k in light_keys} for s in sessions],
        "progress": progress(sessions),
        "patterns": recurring_patterns(sessions),
        "type_distribution": type_distribution(sessions),
        "key_totals": aggregate_keys(sessions),
        "caveat": CAVEAT,
    }
