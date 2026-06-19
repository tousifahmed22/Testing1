"""Deterministic, API-independent speech metrics for mock interviews.

These are computed purely from the answer transcript and its duration, so they
work even when OpenAI is unavailable. They double as ground-truth signals fed
into the LLM analysis and as the heuristic fallback when the LLM can't be called.
"""

import re

FILLER_WORDS = [
    "um", "uh", "er", "ah", "like", "you know", "i mean", "sort of", "kind of",
    "basically", "actually", "literally", "honestly", "right", "so yeah", "i guess",
]

# STAR / structured-answer cue words, used as a light structure signal.
STRUCTURE_CUES = [
    "situation", "task", "action", "result", "for example", "for instance",
    "as a result", "led to", "because", "first", "then", "finally", "specifically",
    "i was responsible", "my role", "the outcome", "we achieved", "i decided",
]


def _word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9']+", text or ""))


def count_filler_words(transcript: str) -> int:
    if not transcript:
        return 0
    lowered = f" {transcript.lower()} "
    total = 0
    for filler in FILLER_WORDS:
        # word-boundary match for multi-word and single-word fillers
        total += len(re.findall(rf"(?<![A-Za-z]){re.escape(filler)}(?![A-Za-z])", lowered))
    return total


def words_per_minute(transcript: str, answer_seconds: float) -> float:
    words = _word_count(transcript)
    if not answer_seconds or answer_seconds <= 0:
        return 0.0
    return round(words / (answer_seconds / 60.0), 1)


def structure_cue_count(transcript: str) -> int:
    if not transcript:
        return 0
    lowered = transcript.lower()
    return sum(1 for cue in STRUCTURE_CUES if cue in lowered)


def pace_label(wpm: float) -> str:
    if wpm == 0:
        return "no speech detected"
    if wpm < 100:
        return "slow"
    if wpm <= 160:
        return "good"
    if wpm <= 190:
        return "slightly fast"
    return "too fast"


def compute(transcript: str, answer_seconds: float) -> dict:
    """Return the deterministic metric bundle for one answer."""
    words = _word_count(transcript)
    wpm = words_per_minute(transcript, answer_seconds)
    fillers = count_filler_words(transcript)
    cues = structure_cue_count(transcript)
    filler_ratio = (fillers / words) if words else 0.0
    return {
        "word_count": words,
        "wpm": wpm,
        "pace_label": pace_label(wpm),
        "filler_count": fillers,
        "filler_ratio": round(filler_ratio, 3),
        "structure_cues": cues,
    }


def heuristic_answer_scores(transcript: str, deterministic: dict) -> dict:
    """Best-effort 0-100 scores when no LLM is available, from deterministic signals."""
    words = deterministic["word_count"]
    wpm = deterministic["wpm"]
    fillers = deterministic["filler_count"]
    cues = deterministic["structure_cues"]

    # Length / substance: ramps up to ~120 words.
    length_score = min(words / 120 * 100, 100)
    # Clarity penalised by filler ratio.
    clarity = max(0.0, 100 - deterministic["filler_ratio"] * 400)
    # Pace closeness to the 100-160 wpm sweet spot.
    if wpm == 0:
        pace_score = 0.0
    elif 100 <= wpm <= 160:
        pace_score = 100.0
    else:
        pace_score = max(0.0, 100 - abs(wpm - 130) * 1.2)
    structure = min(cues / 4 * 100, 100)
    # Confidence proxy: enough words, steady pace, few fillers.
    confidence = round((length_score * 0.4 + clarity * 0.3 + pace_score * 0.3), 1)

    return {
        "clarity": round(clarity, 1),
        "grammar_score": round((clarity * 0.5 + length_score * 0.5), 1),
        "structure_score": round((structure * 0.6 + length_score * 0.4), 1),
        "relevance_score": round(length_score, 1),
        "confidence_score": confidence,
    }
