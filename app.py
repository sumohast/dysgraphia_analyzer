"""
تحلیلگر دیسگرافیا - بک‌اند

دانش‌آموز متن را تایپ می‌کند، متن همراه منابع پاکدل‌ها به مدل زبانی فرستاده می‌شود
و تحلیل ساخت‌یافته (JSON) برمی‌گردد.
"""
import json
import logging
import os
import re
from pathlib import Path

from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openai import BadRequestError, DefaultHttpxClient, OpenAI, RateLimitError
from pydantic import BaseModel, Field

from core.analytics import build_session_record, summarize_student
from core.effectiveness import build_practice_record, effectiveness, target_word_stats
from core.error_analyzer import compare_texts, summarize
from core.exercise_service import build_generation_prompt, extract_sentences, validate_generated
from core.model_results import verified_errors
from core.normalizer import ANALYSIS_OPTIONS, normalize_text
from core.storage import Storage, clean_student_code
from core.targets import build_targets
from core.typing_engine import MAX_EVENTS, analyze_events, to_prompt_lines

load_dotenv()
log = logging.getLogger("uvicorn.error")

BASE = Path(__file__).parent
# مدل زبانی: هر سرویس سازگار با OpenAI (مثلاً tokenrouter). مقدارها در فایل .env تنظیم می‌شود.
LLM_BASE_URL = os.environ["LLM_BASE_URL"]
LLM_API_KEY = os.environ["LLM_API_KEY"]
LLM_MODEL = os.environ["LLM_MODEL"]
LLM_JSON_MODE = os.getenv("LLM_JSON_MODE", "1") == "1"  # اگر gateway خطای response_format داد، خودکار خاموش می‌شود
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "90"))
# بعضی مدل‌ها (مثل Gemma) نقش system را نمی‌پذیرند؛ با LLM_NO_SYSTEM=1 دستورها داخل پیام کاربر قرار می‌گیرد.
LLM_NO_SYSTEM = os.getenv("LLM_NO_SYSTEM", "0") == "1"
# پروکسی فقط برای تماس با مدل زبانی، مثلاً socks5://127.0.0.1:10808 (برای socks باید بستهٔ socksio نصب باشد).
# با این تنظیم دیگر به متغیرهای http_proxy/ALL_PROXY محیط shell وابسته نیستی.
LLM_PROXY = os.getenv("LLM_PROXY", "").strip()
MAX_CHARS = 2000
DB_PATH = os.getenv("DB_PATH", str(BASE / "data" / "sessions.db"))

client = OpenAI(
    api_key=LLM_API_KEY,
    base_url=LLM_BASE_URL,
    timeout=LLM_TIMEOUT,
    http_client=DefaultHttpxClient(proxy=LLM_PROXY, timeout=LLM_TIMEOUT) if LLM_PROXY else None,
)


# ---------- منابع ----------
def load_source_files() -> dict[str, str]:
    """همه فایل‌های .txt و .md داخل پوشه sources/ را به‌صورت {نام فایل: متن} می‌خواند."""
    return {f.name: f.read_text(encoding="utf-8")
            for f in sorted((BASE / "sources").glob("*"))
            if f.suffix.lower() in {".txt", ".md"}}


def load_sources() -> str:
    return "\n\n".join(f"### منبع: {n}\n{t}" for n, t in SOURCE_FILES.items())


SOURCE_FILES = load_source_files()
SOURCES = load_sources()
storage = Storage(DB_PATH)

BAD_CODE_MSG = "کد دانش‌آموز فقط می‌تواند شامل حروف، عدد، خط تیره و زیرخط باشد (حداکثر ۴۰ کاراکتر)."

SYSTEM_PROMPT = f"""
تو یک دستیار غربالگری اولیه برای نارسانویسی (دیسگرافیا) در دانش‌آموزان دبستانی فارسی‌زبان هستی.
تو تشخیص پزشکی نمی‌دهی؛ فقط الگوی خطاها را تحلیل می‌کنی و تمرین پیشنهاد می‌دهی.

وظیفه:
1. متن دانش‌آموز را بخوان و خطاهای نوشتاری را پیدا کن.
2. هر خطا را با یکی از این انواع برچسب بزن:
   حذف، اضافه، جایگزینی، حروف هم‌شکل، حروف هم‌آوا، فاصله‌گذاری، نقطه‌گذاری حروف، وارونه‌نویسی، جابه‌جایی حروف، سایر.
3. با توجه به تعداد، نوع و الگوی خطاها و سرعت نوشتن، توضیح بده که احتمال مشکل در کدام حوزه‌هاست:
   کندنویسی، واج‌آگاهی، حافظه فعال.
4. از میان منابع زیر، تمرین‌های مناسب را انتخاب کن.

قواعد مهم:
- فقط تمرین‌هایی پیشنهاد بده که در منابع زیر وجود دارند و نام یا بخش منبع را در فیلد source بنویس.
  اگر منبع تمرین مناسبی ندارد، فهرست تمرین‌ها را خالی بگذار؛ تمرین از خودت نساز.
- فقط خطاهای واقعاً موجود در متن را گزارش کن. اگر خطایی نیست، فهرست errors را خالی بگذار.
- تفاوت‌های صرفاً ظاهریِ ناشی از صفحه‌کلید (مثل «ي» عربی به‌جای «ی» یا «ك» به‌جای «ک») خطای نوشتاری حساب نمی‌شود.
- اطلاعات «رفتار تایپ» (مکث‌ها، اصلاح‌ها، رگه‌های تایپ) فقط قرینهٔ کمکی است؛ مکث یا اصلاح زیاد به‌تنهایی نشانهٔ مشکل نیست و آن را قطعی تفسیر نکن.
- لحن گزارش محترمانه و غیرقضاوتی باشد و برای معلم یا والدین قابل فهم باشد.
- هرگز نگو «دانش‌آموز دیسگرافیا دارد». از عباراتی مثل «نشانه‌هایی دیده می‌شود» استفاده کن.
- همهٔ خروجی به فارسی باشد.

========== منابع ==========
{SOURCES if SOURCES else "(هنوز منبعی در پوشه sources قرار داده نشده است.)"}
"""


# ---------- ساختار خروجی ----------
class ErrorItem(BaseModel):
    written: str = Field(description="کلمه‌ای که دانش‌آموز نوشته")
    correct: str = Field(description="شکل صحیح")
    type: str = Field(description="نوع خطا")
    note: str = Field(description="توضیح کوتاه")


class Exercise(BaseModel):
    title: str
    source: str = Field(description="نام منبع یا بخشی از بسته که تمرین از آن آمده")
    target_skill: str = Field(description="کندنویسی، واج‌آگاهی یا حافظه فعال")
    how_to: str = Field(description="روش انجام تمرین")


class Analysis(BaseModel):
    errors: list[ErrorItem]
    summary: str = Field(description="خلاصه کلی الگوی خطاها")
    writing_speed_comment: str
    phonological_comment: str
    working_memory_comment: str
    exercises: list[Exercise]
    disclaimer: str


class GeneratedSentences(BaseModel):
    sentences: list[str]


class PracticePlan(BaseModel):
    exercises: list[Exercise]


PRACTICE_SYSTEM_PROMPT = f"""
تو دستیار انتخاب تمرین برای یک دانش‌آموز دبستانی فارسی‌زبان هستی. تشخیص پزشکی نمی‌دهی.
بر اساس «اهداف» که از چند جلسهٔ تکرارشونده به دست آمده، حداکثر ۴ تمرین مناسب را از میان منابع زیر انتخاب کن.
قواعد: فقط تمرین‌هایی که در منابع هست؛ نام منبع را در source بنویس؛ تمرین از خودت نساز؛
اگر تمرین مناسبی نیست فهرست را خالی بگذار؛ لحن محترمانه و غیرقضاوتی؛ خروجی فارسی.

========== منابع ==========
{SOURCES if SOURCES else "(منبعی موجود نیست)"}
"""


def _extract_json(raw: str) -> str:
    """JSON را از پاسخ مدل جدا می‌کند (حذف ```json و متن اضافه قبل و بعد)."""
    raw = re.sub(r"```(?:json)?", "", raw or "").strip()
    i, j = raw.find("{"), raw.rfind("}")
    return raw[i:j + 1] if i != -1 and j > i else raw


def llm_json(system: str, user: str, schema, temperature: float = 0.3, attempts: int = 2):
    """
    از مدل زبانی خروجی JSON می‌گیرد و با pydantic اعتبارسنجی می‌کند.
    چون همهٔ سرویس‌ها schema اجباری ندارند، schema در پرامپت می‌آید و در صورت JSON نامعتبر یک بار دوباره پرسیده می‌شود.
    """
    global LLM_JSON_MODE
    schema_text = json.dumps(schema.model_json_schema(), ensure_ascii=False)
    instructions = (f"{system}\n\nخروجی باید فقط یک شیء JSON معتبر مطابق این JSON Schema باشد؛ "
                    f"بدون توضیح اضافه و بدون ```:\n{schema_text}")
    if LLM_NO_SYSTEM:
        messages = [{"role": "user", "content": f"{instructions}\n\n---\n{user}"}]
    else:
        messages = [{"role": "system", "content": instructions}, {"role": "user", "content": user}]
    last_err = None
    for _ in range(attempts):
        kwargs = {"model": LLM_MODEL, "messages": messages, "temperature": temperature}
        if LLM_JSON_MODE:
            kwargs["response_format"] = {"type": "json_object"}
        try:
            resp = client.chat.completions.create(**kwargs)
        except BadRequestError:
            if not LLM_JSON_MODE:
                raise
            LLM_JSON_MODE = False  # این gateway حالت JSON را قبول نمی‌کند؛ بدون آن ادامه می‌دهیم
            kwargs.pop("response_format")
            resp = client.chat.completions.create(**kwargs)
        raw = resp.choices[0].message.content or ""
        try:
            return schema.model_validate_json(_extract_json(raw))
        except ValueError as e:  # شامل ValidationError در pydantic
            last_err = e
            messages = messages + [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": f"JSON نامعتبر بود ({str(e)[:300]}). فقط JSON معتبر مطابق schema برگردان."},
            ]
    raise ValueError(f"پاسخ مدل قابل خواندن نبود: {str(last_err)[:200]}")


# ---------- API ----------
class TypingEvent(BaseModel):
    t: float = Field(ge=0, description="میلی‌ثانیه از اولین رویداد")
    o: Literal["i", "d", "p", "o"] = Field(description="درج، حذف، چسباندن، سایر")
    n: int = Field(default=1, ge=0, le=5000)
    c: str | None = Field(default=None, max_length=24)


class AnalyzeRequest(BaseModel):
    text: str
    duration_seconds: float | None = None
    events: list[TypingEvent] | None = Field(default=None, max_length=MAX_EVENTS)
    student_code: str | None = Field(default=None, max_length=80, description="کد مستعار؛ اگر داده شود جلسه ذخیره می‌شود")


app = FastAPI(title="Dysgraphia Analyzer")


@app.post("/api/analyze")
def analyze(req: AnalyzeRequest):
    try:
        student_code = clean_student_code(req.student_code)
    except ValueError:
        raise HTTPException(400, BAD_CODE_MSG)

    # متن اصلی دانش‌آموز همیشه حفظ می‌شود؛ نسخهٔ استانداردشده فقط برای تحلیل است.
    norm = normalize_text(req.text.strip(), ANALYSIS_OPTIONS)
    original_text = norm.original_text
    text = norm.normalized_text

    if not text:
        raise HTTPException(400, "متنی وارد نشده است.")
    if len(original_text) > MAX_CHARS:
        raise HTTPException(400, f"متن نباید بیش از {MAX_CHARS} حرف باشد.")

    words = len(text.split())
    sentences = max(1, len([s for s in text.replace("؟", ".").replace("!", ".").split(".") if s.strip()]))

    wpm = None
    if req.duration_seconds and req.duration_seconds > 3:
        wpm = round(words / (req.duration_seconds / 60), 1)

    speed_line = (
        f"سرعت نوشتن: {wpm} کلمه در دقیقه (مدت: {round(req.duration_seconds)} ثانیه)"
        if wpm
        else "سرعت نوشتن: نامشخص"
    )
    typing = analyze_events(
        [e.model_dump() for e in req.events] if req.events else None,
        word_count=words,
        final_length=len(text),
    )
    typing_block = to_prompt_lines(typing) if req.events else "رفتار تایپ: ثبت نشده"

    user_msg = (
        f"{speed_line}\nتعداد کلمات: {words}\n"
        f"--- رفتار تایپ ---\n{typing_block}\n\n"
        f"متن دانش‌آموز:\n{text}"
    )

    try:
        result = llm_json(SYSTEM_PROMPT, user_msg, Analysis, temperature=0.2)
    except RateLimitError as e:
        # بدنهٔ کامل خطا نشان می‌دهد سهمیهٔ روزانه تمام شده یا ظرفیت مشترک مدل رایگان پر است
        log.error("LLM rate limited (%s): %s | body=%s", LLM_MODEL, e, getattr(e, "body", None))
        raise HTTPException(429, "ظرفیت یا سهمیهٔ مدل زبانی (نسخهٔ رایگان) فعلاً پر است. "
                                 "چند دقیقه بعد دوباره تلاش کن؛ اگر تکرار شد سقف روزانه تمام شده است.")
    except Exception as e:  # noqa: BLE001
        log.error("LLM call failed (%s @ %s): %s: %s | body=%s", LLM_MODEL, LLM_BASE_URL,
                  type(e).__name__, e, getattr(e, "body", None))
        raise HTTPException(502, f"خطا در ارتباط با مدل زبانی: {e}")

    analysis = result.model_dump()

    # نوع هر خطا را موتور قطعی تعیین می‌کند؛ برچسب مدل زبانی در ai_type می‌ماند.
    # found_in_text نشان می‌دهد کلمهٔ گزارش‌شده واقعاً در متن دانش‌آموز هست یا نه.
    verified = verified_errors(text, analysis["errors"])
    analysis["errors"] = [e for e, _ in verified]
    error_stats = summarize([r for _, r in verified], words)

    stats = {
        "words": words,
        "sentences": sentences,
        "seconds": round(req.duration_seconds) if req.duration_seconds else None,
        "wpm": wpm,
    }

    session = None
    if student_code:
        # فقط شاخص‌ها و جفت‌های خطا ذخیره می‌شود؛ متن خام و رویدادهای تایپ ذخیره نمی‌شوند.
        rec_db = build_session_record(stats, typing, error_stats, analysis["errors"])
        session = {**storage.save_session(student_code, rec_db), "student_code": student_code}

    return {
        "session": session,
        "stats": stats,
        "normalization": norm.to_dict(),
        "typing": typing,
        "error_stats": error_stats,
        "analysis": analysis,
    }


app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")


@app.get("/")
def index():
    return FileResponse(BASE / "static" / "index.html")


# ---------- تاریخچه و پیشرفت ----------
@app.get("/api/students/{code}/progress")
def student_progress(code: str):
    try:
        c = clean_student_code(code)
    except ValueError:
        raise HTTPException(400, BAD_CODE_MSG)
    if not c:
        raise HTTPException(400, "کد دانش‌آموز لازم است.")
    return {"student_code": c, **summarize_student(storage.list_sessions(c))}


@app.delete("/api/students/{code}")
def delete_student(code: str):
    try:
        c = clean_student_code(code)
    except ValueError:
        raise HTTPException(400, BAD_CODE_MSG)
    if not c:
        raise HTTPException(400, "کد دانش‌آموز لازم است.")
    return {"student_code": c, "deleted_sessions": storage.delete_student(c)}


# ---------- تمرین شخصی‌سازی‌شده (Phase 6) ----------
PRACTICE_COUNT = 5


@app.get("/api/students/{code}/practice")
def student_practice(code: str):
    try:
        c = clean_student_code(code)
    except ValueError:
        raise HTTPException(400, BAD_CODE_MSG)
    if not c:
        raise HTTPException(400, "کد دانش‌آموز لازم است.")

    targets = build_targets(summarize_student(storage.list_sessions(c)))
    out = {"student_code": c, "targets": targets, "exercises": [], "sentences": [], "notes": []}
    if not targets["sufficient"]:
        return out

    # 1) جمله‌های تمرین: اول از منابع (املای قابل‌اعتماد)
    sentences = extract_sentences(SOURCE_FILES, targets["letters"], targets["pairs"],
                                  targets["words"], limit=PRACTICE_COUNT)

    # 2) فقط اگر منابع کافی نبود، با مدل زبانی تولید می‌شود و خروجی اعتبارسنجی می‌گردد
    if len(sentences) < 3 and targets["letters"]:
        need = PRACTICE_COUNT - len(sentences)
        try:
            for _ in range(2):
                gen = llm_json("تو نویسندهٔ جمله‌های ساده برای تمرین تایپ کودکان فارسی‌زبان هستی.",
                                  build_generation_prompt(targets["letters"], targets["pairs"], need + 2),
                                  GeneratedSentences, temperature=0.6)
                ok, _rejected = validate_generated(gen.sentences, targets["letters"], limit=need)
                have = {x["text"] for x in sentences}
                sentences += [x for x in ok if x["text"] not in have]
                if len(sentences) >= 3:
                    break
            if any(x["generated"] for x in sentences):
                out["notes"].append("بخشی از جمله‌ها با AI تولید شده و باید پیش از استفاده توسط معلم بازبینی شود.")
        except Exception as e:  # noqa: BLE001
            out["notes"].append(f"تولید جملهٔ تکمیلی انجام نشد: {e}")
    out["sentences"] = sentences[:PRACTICE_COUNT]

    # 3) تمرین‌های آموزشی: فقط انتخاب از منابع
    if SOURCES:
        desc = "؛ ".join(r["text"] for r in targets["reasons"]) or "کلمه‌های تکراری"
        try:
            plan = llm_json(PRACTICE_SYSTEM_PROMPT,
                               f"اهداف: {desc}\nحروف هدف: {'، '.join(targets['letters'])}", PracticePlan)
            out["exercises"] = [e.model_dump() for e in plan.exercises][:4]
        except Exception as e:  # noqa: BLE001
            out["notes"].append(f"انتخاب تمرین از منابع انجام نشد: {e}")
    return out


class PracticeCheck(BaseModel):
    reference: str = Field(max_length=1500, description="متن مرجعی که باید تایپ می‌شد")
    text: str = Field(max_length=MAX_CHARS, description="متنی که دانش‌آموز تایپ کرد")
    student_code: str | None = Field(default=None, max_length=80, description="اگر داده شود نتیجه به‌عنوان جلسهٔ تمرین ذخیره می‌شود")


@app.post("/api/practice/check")
def practice_check(req: PracticeCheck):
    """مقایسهٔ قطعی (بدون AI) متن تایپ‌شده با متن مرجع."""
    try:
        student_code = clean_student_code(req.student_code)
    except ValueError:
        raise HTTPException(400, BAD_CODE_MSG)
    ref_words = len(normalize_text(req.reference, ANALYSIS_OPTIONS).normalized_text.split())
    typed = normalize_text(req.text, ANALYSIS_OPTIONS).normalized_text
    if not ref_words:
        raise HTTPException(400, "متن مرجع خالی است.")
    if not typed:
        raise HTTPException(400, "متنی تایپ نشده است.")
    records = compare_texts(req.text, req.reference)
    stats = summarize(records, ref_words)

    # ذخیرهٔ جلسهٔ تمرین: اهداف از تاریخچهٔ ذخیره‌شده در سرور محاسبه می‌شود، نه از ورودی کلاینت.
    saved = None
    if student_code:
        targets = build_targets(summarize_student(storage.list_sessions(student_code)))
        if targets["sufficient"]:
            ref_list = normalize_text(req.reference, ANALYSIS_OPTIONS).normalized_text.split()
            t_err, t_opp = target_word_stats(records, ref_list, targets["letters"])
            rec = build_practice_record(records, stats, ref_words, len(typed.split()), targets, t_err, t_opp)
            saved = storage.save_session(student_code, rec, kind="practice")

    return {
        "reference_words": ref_words,
        "typed_words": len(typed.split()),
        "errors": [{k: v for k, v in r.to_dict().items() if k != "ops"} for r in records],
        "stats": stats,
        "saved": saved,
    }


@app.get("/api/students/{code}/effectiveness")
def student_effectiveness(code: str):
    try:
        c = clean_student_code(code)
    except ValueError:
        raise HTTPException(400, BAD_CODE_MSG)
    if not c:
        raise HTTPException(400, "کد دانش‌آموز لازم است.")
    return {"student_code": c, **effectiveness(storage.list_sessions(c, kind="free"),
                                               storage.list_sessions(c, kind="practice"))}
