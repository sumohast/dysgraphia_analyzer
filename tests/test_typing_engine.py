import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.typing_engine import analyze_events, clean_events, to_prompt_lines  # noqa: E402


def mk(seq):
    """seq: فهرست (فاصله از رویداد قبلی بر حسب ms، op، n)"""
    t, out = 0, []
    for gap, o, *n in seq:
        t += gap
        out.append({"t": t, "o": o, "n": n[0] if n else 1})
    return out


def test_clean_events_filters_and_sorts():
    raw = [{"t": 50, "o": "i"}, {"t": 10, "o": "i"}, {"t": -5, "o": "i"},
           {"t": 1, "o": "x"}, {"o": "i"}, {"t": "a", "o": "i"}]
    out = clean_events(raw)
    assert [e["t"] for e in out] == [10, 50]
    assert clean_events(None) == []


def test_nonfinite_timestamps_are_ignored():
    assert clean_events([{"t": float("inf"), "o": "i"},
                         {"t": float("nan"), "o": "i"}]) == []


def test_empty_final_text_has_zero_retention():
    r = analyze_events(mk([(100, "i")] * 10), final_length=0)
    assert r["corrections"]["retained_ratio"] == 0


def test_insufficient_data():
    r = analyze_events(mk([(0, "i")] * 3))
    assert r["sufficient_data"] is False
    assert any(f["code"] == "few_events" for f in r["flags"])


def test_pauses_and_active_time():
    # 10 کلید با فاصلهٔ 200ms، یک مکث 3000ms، 10 کلید دیگر
    seq = [(0, "i")] + [(200, "i")] * 9 + [(3000, "i")] + [(200, "i")] * 9
    r = analyze_events(mk(seq), word_count=4)
    assert r["pauses"]["count"] == 1
    assert r["pauses"]["longest_seconds"] == 3.0
    assert r["bursts"]["count"] == 2
    assert r["span_seconds"] == 6.6
    assert r["active_seconds"] == 3.6  # 6.6 - 3.0
    assert r["active_wpm"] == round(4 / (3.6 / 60), 1)


def test_corrections_immediate_delayed_after_pause():
    seq = [(0, "i")] + [(200, "i")] * 9            # تایپ عادی
    seq += [(300, "d"), (150, "d")]                  # اصلاح فوری، طول 2
    seq += [(200, "i")] * 3
    seq += [(1500, "d")]                             # اصلاح با تأخیر
    seq += [(200, "i")]
    seq += [(2500, "d"), (150, "d"), (150, "d")]     # بعد از مکث، طول 3
    r = analyze_events(mk(seq), final_length=10)
    c = r["corrections"]
    assert c["episodes"] == 3
    assert (c["immediate"], c["delayed"], c["after_pause"]) == (1, 1, 1)
    assert c["deleted_chars"] == 6
    assert c["inserted_chars"] == 14
    assert c["longest_episode"] == 3
    assert c["correction_rate"] == round(6 / 14, 3)
    assert c["retained_ratio"] == round(10 / 14, 3)


def test_selection_delete_counts_n():
    seq = [(0, "i")] + [(200, "i")] * 11 + [(200, "d", 5)]
    c = analyze_events(mk(seq))["corrections"]
    assert c["deleted_chars"] == 5 and c["episodes"] == 1


def test_paste_flagged_and_not_counted_as_keys():
    seq = [(0, "i")] + [(200, "i")] * 11 + [(500, "p", 40)]
    r = analyze_events(mk(seq))
    assert r["paste_events"] == 1 and r["pasted_chars"] == 40
    assert any(f["code"] == "paste" for f in r["flags"])
    assert r["key_events"] == 12


def test_rhythm_stats_and_prompt():
    seq = [(0, "i")] + [(200, "i")] * 14
    r = analyze_events(mk(seq), word_count=3)
    assert r["interkey_ms"]["mean"] == 200 and r["interkey_ms"]["cv"] == 0
    assert "کلمه در دقیقه" in to_prompt_lines(r)
    assert "کافی نیست" in to_prompt_lines({"sufficient_data": False})


def kmk(seq):
    t, out = 0, []
    for gap, o, c in seq:
        t += gap
        e = {"t": t, "o": o, "n": 1}
        if c:
            e["c"] = c
        out.append(e)
    return out


def test_key_stats_counts_fixes_and_gaps():
    from core.typing_engine import key_stats
    evs = kmk([(0, "i", "KeyS"), (200, "i", "KeyW"), (300, "i", "KeyD"),
               (400, "d", None), (100, "d", None),      # دو حرف آخر (D و W) پاک می‌شوند
               (250, "i", "KeyE"), (5000, "i", "KeyS")])  # فاصلهٔ ۵ ثانیه در میانگین نمی‌آید
    k = key_stats(clean_events(evs))
    assert k["KeyS"]["n"] == 2 and k["KeyS"]["fixed"] == 0
    assert k["KeyW"]["fixed"] == 1 and k["KeyD"]["fixed"] == 1
    assert k["KeyW"]["gap_sum"] == 200 and k["KeyW"]["gap_n"] == 1
    assert k["KeyS"]["gap_n"] == 0  # اولین S گپ ندارد؛ دومی بعد از مکث طولانی است
    assert k["KeyE"]["gap_sum"] == 250


def test_key_stats_ignores_invalid_codes_and_paste_placeholder():
    from core.typing_engine import key_stats
    evs = kmk([(0, "i", "evil<script>"), (100, "i", "KeyA"), (100, "p", None), (100, "d", None)])
    evs[2]["n"] = 3
    k = key_stats(clean_events(evs))
    assert list(k) == ["KeyA"]
    assert k["KeyA"]["fixed"] == 0  # پاک‌شدن مربوط به متن چسبانده‌شده است


def test_analyze_events_exposes_keys():
    evs = kmk([(0, "i", "KeyA")] + [(200, "i", "KeyB")] * 12)
    r = analyze_events(evs)
    assert r["keys"]["KeyB"]["n"] == 12
