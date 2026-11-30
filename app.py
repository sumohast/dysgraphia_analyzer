"""
تحلیلگر دیسگرافیا - بک‌اند
دانش‌آموز متن را تایپ می‌کند، متن همراه منابع پاکدل‌ها به Gemini فرستاده می‌شود
و تحلیل ساخت‌یافته (JSON) برمی‌گردد.
"""
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

load_dotenv()

BASE = Path(__file__).parent
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
MAX_CHARS = 2000

client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])


# ---------- منابع ----------
def load_sources() -> str:
    """همه فایل‌های .txt و .md داخل پوشه sources/ را می‌خواند."""
    parts = []
    for f in sorted((BASE / "sources").glob("*")):
        if f.suffix.lower() in {".txt", ".md"}:
            parts.append(f"### منبع: {f.name}\n{f.read_text(encoding='utf-8')}")
    return "\n\n".join(parts)


SOURCES = load_sources()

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


# ---------- API ----------
class AnalyzeRequest(BaseModel):
    text: str
    duration_seconds: float | None = None


app = FastAPI(title="Dysgraphia Analyzer")


@app.post("/api/analyze")
def analyze(req: AnalyzeRequest):
    text = req.text.strip()
    if not text:
        raise HTTPException(400, "متنی وارد نشده است.")
    if len(text) > MAX_CHARS:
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
    user_msg = f"{speed_line}\nتعداد کلمات: {words}\n\nمتن دانش‌آموز:\n{text}"

    try:
        resp = client.models.generate_content(
            model=MODEL,
            contents=user_msg,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_schema=Analysis,
                temperature=0.2,
            ),
        )
        result = resp.parsed
        if result is None:
            raise ValueError("پاسخ مدل قابل خواندن نبود.")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"خطا در ارتباط با Gemini: {e}")

    return {
        "stats": {
            "words": words,
            "sentences": sentences,
            "seconds": round(req.duration_seconds) if req.duration_seconds else None,
            "wpm": wpm,
        },
        "analysis": result.model_dump(),
    }


app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")


@app.get("/")
def index():
    return FileResponse(BASE / "static" / "index.html")