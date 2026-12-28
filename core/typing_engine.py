"""
موتور رفتار تایپ (Phase 3)

ورودی: فهرست رویدادهای ثبت‌شده در مرورگر، هرکدام به شکل
    {"t": میلی‌ثانیه از اولین رویداد, "o": "i"|"d"|"p"|"o", "n": تعداد نویسه, "c": کد کلید (اختیاری)}
    i = درج، d = حذف (Backspace/Delete)، p = چسباندن، o = سایر (undo/redo)

خروجی: مکث‌ها، رگه‌های تایپ، الگوی اصلاح و ریتم تایپ.
این تحلیل صرفاً توصیفی است و تشخیص پزشکی نیست.
"""

from __future__ import annotations

import re
import math
from statistics import mean, median, pstdev

PAUSE_MS = 2000          # فاصلهٔ بین دو کلید که «مکث» حساب می‌شود
BURST_GAP_MS = 1000      # فاصله‌ای که رگهٔ تایپ را قطع می‌کند
IMMEDIATE_FIX_MS = 1000  # اصلاح در کمتر از این زمان = اصلاح فوری
MIN_KEY_EVENTS = 10      # کمتر از این، تحلیل معنادار نیست
MAX_EVENTS = 10000
VALID_OPS = {"i", "d", "p", "o"}
MAX_STACK = 5000
# فقط کدهای کلید فیزیکیِ شناخته‌شده پذیرفته می‌شود (رشتهٔ دلخواه ذخیره نمی‌شود)
_KEY_RE = re.compile(r"^(Key[A-Z]|Digit[0-9]|Semicolon|Quote|Comma|Period|Slash|BracketLeft|"
                     r"BracketRight|Backquote|Minus|Equal|Backslash|Space)$")


def clean_events(raw: list[dict] | None) -> list[dict]:
    """رویدادهای نامعتبر را حذف و بقیه را بر اساس زمان مرتب می‌کند."""
    out = []
    for e in (raw or [])[:MAX_EVENTS]:
        try:
            t = float(e["t"])
            o = e["o"]
            n = int(e.get("n", 1) or 1)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if not math.isfinite(t) or t < 0 or o not in VALID_OPS:
            continue
        out.append({"t": t, "o": o, "n": max(0, min(n, 5000)), "c": e.get("c")})
    out.sort(key=lambda e: e["t"])
    return out


def _stats(values: list[float]) -> dict | None:
    if not values:
        return None
    s = sorted(values)
    m = mean(s)
    return {
        "mean": round(m, 1),
        "median": round(median(s), 1),
        "p90": round(s[int(0.9 * (len(s) - 1))], 1),
        "max": round(s[-1], 1),
        "cv": round(pstdev(s) / m, 2) if m else None,  # ضریب تغییرات = ناپایداری ریتم
    }


def key_stats(evs: list[dict]) -> dict:
    """
    شمارش تجمعی به‌ازای هر کلید فیزیکی (بدون حفظ ترتیب تایپ):
      n = تعداد دفعات زده‌شدن، fixed = چند بار نویسهٔ این کلید بعداً پاک شده،
      gap_sum/gap_n = مجموع و تعداد فاصلهٔ زمانی قبل از کلید (برای میانگین مکث).
    پاک‌شدن با شبیه‌سازی پشتهٔ نویسه‌ها به کلیدِ مربوط نسبت داده می‌شود (فرض: مکان‌نما انتهای متن است).
    """
    table: dict[str, dict] = {}
    stack: list[str | None] = []
    prev_t = None

    def rec(code):
        return table.setdefault(code, {"n": 0, "fixed": 0, "gap_sum": 0.0, "gap_n": 0})

    for e in evs:
        if e["o"] == "i":
            code = e.get("c") if isinstance(e.get("c"), str) and _KEY_RE.match(e["c"]) else None
            if code:
                r = rec(code)
                r["n"] += 1
                if prev_t is not None and 0 <= e["t"] - prev_t < PAUSE_MS:
                    r["gap_sum"] += e["t"] - prev_t
                    r["gap_n"] += 1
            if len(stack) < MAX_STACK:
                stack.append(code)
            prev_t = e["t"]
        elif e["o"] == "d":
            for _ in range(min(e["n"], len(stack))):
                code = stack.pop()
                if code:
                    rec(code)["fixed"] += 1
            prev_t = e["t"]
        elif e["o"] == "p":
            stack.extend([None] * max(0, min(e["n"], 2000, MAX_STACK - len(stack))))
    for r in table.values():
        r["gap_sum"] = round(r["gap_sum"], 1)
    return table


def analyze_events(events: list[dict] | None, word_count: int | None = None,
                   final_length: int | None = None) -> dict:
    evs = clean_events(events)
    keys = [e for e in evs if e["o"] in ("i", "d")]
    pastes = [e for e in evs if e["o"] == "p"]
    undos = [e for e in evs if e["o"] == "o"]

    flags = []
    if pastes:
        flags.append({"code": "paste", "message": "بخشی از متن چسبانده شده؛ سرعت و الگوی تایپ قابل‌اتکا نیست."})
    if undos:
        flags.append({"code": "undo", "message": "از undo/redo استفاده شده است."})

    result: dict = {
        "sufficient_data": len(keys) >= MIN_KEY_EVENTS,
        "key_events": len(keys),
        "paste_events": len(pastes),
        "pasted_chars": sum(p["n"] for p in pastes),
        "flags": flags,
    }
    keys_table = key_stats(evs)
    if keys_table:
        result["keys"] = keys_table
    if not result["sufficient_data"]:
        flags.append({"code": "few_events", "message": "داده‌ٔ تایپ برای تحلیل رفتار کافی نیست."})
        return result

    # ----- فاصله‌ها و مکث‌ها -----
    gaps = [b["t"] - a["t"] for a, b in zip(keys, keys[1:])]
    typing_gaps = [g for g in gaps if g < PAUSE_MS]
    pauses = [g for g in gaps if g >= PAUSE_MS]
    span_ms = keys[-1]["t"] - keys[0]["t"]
    active_ms = max(0.0, span_ms - sum(pauses))

    active_wpm = None
    if word_count and active_ms >= 3000:
        active_wpm = round(word_count / (active_ms / 60000), 1)

    result.update({
        "span_seconds": round(span_ms / 1000, 1),
        "active_seconds": round(active_ms / 1000, 1),
        "active_wpm": active_wpm,
        "interkey_ms": _stats(typing_gaps),
        "pauses": {
            "count": len(pauses),
            "total_seconds": round(sum(pauses) / 1000, 1),
            "longest_seconds": round(max(pauses) / 1000, 1) if pauses else 0,
            "per_minute": round(len(pauses) / (span_ms / 60000), 1) if span_ms >= 10000 else None,
        },
    })

    # ----- رگه‌های تایپ -----
    bursts, cur = [], [keys[0]]
    for prev, k in zip(keys, keys[1:]):
        if k["t"] - prev["t"] >= BURST_GAP_MS:
            bursts.append(cur)
            cur = []
        cur.append(k)
    bursts.append(cur)
    speeds = [(len(b) - 1) / ((b[-1]["t"] - b[0]["t"]) / 1000)
              for b in bursts if len(b) >= 3 and b[-1]["t"] > b[0]["t"]]
    result["bursts"] = {
        "count": len(bursts),
        "mean_length": round(mean(len(b) for b in bursts), 1),
        "longest": max(len(b) for b in bursts),
        "median_keys_per_second": round(median(speeds), 1) if speeds else None,
    }

    # ----- اصلاح خطا -----
    inserted = sum(k["n"] for k in keys if k["o"] == "i")
    deleted = sum(k["n"] for k in keys if k["o"] == "d")
    episodes = []  # هر اپیزود = چند حذف پشت‌سرهم
    for idx, k in enumerate(keys):
        if k["o"] != "d" or (idx > 0 and keys[idx - 1]["o"] == "d"):
            continue
        length = 0
        j = idx
        while j < len(keys) and keys[j]["o"] == "d":
            length += keys[j]["n"]
            j += 1
        gap = k["t"] - keys[idx - 1]["t"] if idx > 0 else None
        kind = ("immediate" if gap is not None and gap < IMMEDIATE_FIX_MS
                else "after_pause" if gap is not None and gap >= PAUSE_MS
                else "delayed")
        episodes.append({"length": length, "kind": kind})

    result["corrections"] = {
        "inserted_chars": inserted,
        "deleted_chars": deleted,
        "correction_rate": round(deleted / inserted, 3) if inserted else None,
        "episodes": len(episodes),
        "mean_episode_length": round(mean(e["length"] for e in episodes), 1) if episodes else 0,
        "longest_episode": max((e["length"] for e in episodes), default=0),
        "immediate": sum(e["kind"] == "immediate" for e in episodes),
        "delayed": sum(e["kind"] == "delayed" for e in episodes),
        "after_pause": sum(e["kind"] == "after_pause" for e in episodes),
        "retained_ratio": round(min(1.0, max(0, final_length) / inserted), 3)
                          if final_length is not None and inserted else None,
    }
    return result


def to_prompt_lines(m: dict) -> str:
    """خلاصهٔ کوتاهِ رفتار تایپ برای ارسال به مدل زبانی."""
    if not m.get("sufficient_data"):
        return "رفتار تایپ: داده کافی نیست"
    c, p, b = m["corrections"], m["pauses"], m["bursts"]
    lines = [
        f"سرعت تایپ فعال (بدون مکث‌ها): {m['active_wpm'] if m['active_wpm'] is not None else 'نامشخص'} کلمه در دقیقه",
        f"مکث‌های بیش از {PAUSE_MS // 1000} ثانیه: {p['count']} بار (طولانی‌ترین {p['longest_seconds']} ثانیه)",
        f"نرخ اصلاح (حروف حذف‌شده نسبت به نوشته‌شده): {c['correction_rate']}",
        f"اپیزودهای اصلاح: {c['episodes']} (فوری {c['immediate']}، با تأخیر {c['delayed']}، بعد از مکث {c['after_pause']})",
        f"میانگین طول رگهٔ تایپ بدون وقفه: {b['mean_length']} کلید",
    ]
    if m["paste_events"]:
        lines.append("هشدار: بخشی از متن چسبانده شده است")
    return "\n".join(lines)
