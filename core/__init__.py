from .analytics import aggregate_keys, build_session_record, progress, recurring_patterns, summarize_student
from .effectiveness import build_practice_record, effectiveness, target_word_stats
from .error_analyzer import ErrorRecord, classify_pair, compare_texts, summarize
from .exercise_service import build_generation_prompt, extract_sentences, validate_generated
from .normalizer import NormalizationResult, NormalizerOptions, normalize, normalize_text
from .storage import Storage, clean_student_code
from .targets import build_targets
from .typing_engine import analyze_events, key_stats, to_prompt_lines
