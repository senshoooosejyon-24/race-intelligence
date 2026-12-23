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

def predict(entrants: list[Entrant], venue_code: int | None = None, use_learned: bool = True) -> dict:
    from .probability import place_probabilities, plackett_luce_top3
    strengths = [(strength_v2(e, venue_code) if use_learned else strength(e)) for e in entrants]
    places = place_probabilities(strengths)
    triples = plackett_luce_top3(strengths)
    trifecta = sorted(
        ({"combination": "-".join(str(entrants[i].frame) for i in combo),
          "probability": p} for combo, p in triples.items()),
        key=lambda x: -x["probability"])
    return {
        "model": "learned-v1 (time-split validated)" if (use_learned and learned_weights()) else "baseline-v0 (hand-weighted, uncalibrated)",
        "entrants": [{"frame": e.frame, "name": e.name, "grade": e.grade,
                      "strength": round(strengths[i], 4), **places[i]}
                     for i, e in enumerate(entrants)],
        "trifecta_top": trifecta[:20],
    }

# --- 学習モデル用特徴量（learn.pyと共有） ---
FEATURE_NAMES = (["frame2","frame3","frame4","frame5","frame6","grade",
                  "nat_win","nat_top2","local_win","motor_top2","boat_top2"]
                 + [f"venue{vc}_frame1" for vc in range(1,25)])

def features(e: Entrant, venue_code: int | None = None) -> list[float]:
    f = [1.0 if e.frame == k else 0.0 for k in (2,3,4,5,6)]
    f.append(GRADE_SCORE.get(e.grade, 0.0))
    f.append(_z(e.national_win_rate, 5.0, 1.5))
    f.append(_z(e.national_top2_rate, 35.0, 15.0))
    f.append(_z(e.local_win_rate, 5.0, 1.5))
    f.append(_z(e.motor_top2_rate, 35.0, 15.0))
    f.append(_z(e.boat_top2_rate, 35.0, 15.0))
    f += [1.0 if (venue_code == vc and e.frame == 1) else 0.0 for vc in range(1,25)]
    return f

_weights_cache = None
def learned_weights():
    """data/model_weights.json があれば読む（検証で勝った場合のみ保存される）。"""
    global _weights_cache
    if _weights_cache is None:
        import json
        from pathlib import Path
        p = Path(__file__).resolve().parents[2] / "data" / "model_weights.json"
        try:
            _weights_cache = json.loads(p.read_text())["weights"]
        except Exception:
            _weights_cache = []
    return _weights_cache or None

def strength_v2(e: Entrant, venue_code: int | None = None) -> float:
    w = learned_weights()
    if not w:
        return strength(e)
    return sum(wi * fi for wi, fi in zip(w, features(e, venue_code)))
