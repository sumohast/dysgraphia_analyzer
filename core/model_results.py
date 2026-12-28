"""Reconcile model-proposed errors with the normalized student text."""

from __future__ import annotations

import re
from collections.abc import Iterable

from .error_analyzer import ErrorRecord, classify_pair
from .normalizer import ANALYSIS_OPTIONS, normalize


def verified_errors(text: str, proposed: Iterable[dict]) -> list[tuple[dict, ErrorRecord]]:
    """Keep distinct, text-grounded proposals and classify them deterministically.

    A proposal cannot establish that the suggested correction is linguistically
    correct. Matching whole words and limiting matches to their occurrence count
    prevents substrings and duplicate proposals from inflating the statistics.
    """
    normalized = normalize(text, ANALYSIS_OPTIONS)
    remaining: dict[str, int] = {}
    verified = []
    for proposal in proposed:
        written = normalize(proposal.get("written", ""), ANALYSIS_OPTIONS)
        if not written:
            continue
        record = classify_pair(written, proposal.get("correct", ""))
        if record is None:
            continue
        if written not in remaining:
            pattern = rf"(?<![\w\u200c]){re.escape(written)}(?![\w\u200c])"
            remaining[written] = len(re.findall(pattern, normalized))
        if remaining[written] == 0:
            continue
        remaining[written] -= 1
        verified.append(({
            **proposal,
            "ai_type": proposal.get("type"),
            "type": record.type,
            "detail": record.detail,
            "confusion": record.confusion,
            "found_in_text": True,
        }, record))
    return verified
