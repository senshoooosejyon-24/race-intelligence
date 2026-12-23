"""Baseline v0 strength model for boat racing.

Transparent hand-weighted score from program-table features. This is a
BASELINE to beat, not a trained model: weights must be replaced by a model
fit on time-split historical data (see TASKS.md Phase 3) and probabilities
must be calibration-checked (Brier / log loss) before being trusted.
"""
from __future__ import annotations
from dataclasses import dataclass

GRADE_SCORE = {"A1": 1.0, "A2": 0.55, "B1": 0.15, "B2": -0.25}
# 1コースの優位は競艇で最も強い既知の要因。枠番ごとの基準値（要検証）。
FRAME_SCORE = {1: 1.15, 2: 0.25, 3: 0.10, 4: 0.0, 5: -0.20, 6: -0.45}

@dataclass
class Entrant:
    frame: int
    reg_no: int
    name: str
    age: int | None = None
    branch: str = ""
    weight: float | None = None
    grade: str = ""
    national_win_rate: float | None = None
    national_top2_rate: float | None = None
    local_win_rate: float | None = None
    local_top2_rate: float | None = None
    motor_no: int | None = None
    motor_top2_rate: float | None = None
    boat_no: int | None = None
    boat_top2_rate: float | None = None

def _z(value: float | None, center: float, scale: float) -> float:
    return 0.0 if value is None else (value - center) / scale

def strength(e: Entrant) -> float:
    s = FRAME_SCORE.get(e.frame, 0.0)
    s += GRADE_SCORE.get(e.grade, 0.0)
    s += 0.55 * _z(e.national_win_rate, 5.0, 1.5)
    s += 0.30 * _z(e.national_top2_rate, 35.0, 15.0)
    s += 0.25 * _z(e.local_win_rate, 5.0, 1.5)
    s += 0.20 * _z(e.motor_top2_rate, 35.0, 15.0)
    s += 0.10 * _z(e.boat_top2_rate, 35.0, 15.0)
    return s

def predict(entrants: list[Entrant]) -> dict:
    from .probability import place_probabilities, plackett_luce_top3
    strengths = [strength(e) for e in entrants]
    places = place_probabilities(strengths)
    triples = plackett_luce_top3(strengths)
    trifecta = sorted(
        ({"combination": "-".join(str(entrants[i].frame) for i in combo),
          "probability": p} for combo, p in triples.items()),
        key=lambda x: -x["probability"])
    return {
        "model": "baseline-v0 (hand-weighted, uncalibrated)",
        "entrants": [{"frame": e.frame, "name": e.name, "grade": e.grade,
                      "strength": round(strengths[i], 4), **places[i]}
                     for i, e in enumerate(entrants)],
        "trifecta_top": trifecta[:20],
    }
