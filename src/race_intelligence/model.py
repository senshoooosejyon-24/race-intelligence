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

def predict(entrants: list[Entrant], venue_code: int | None = None, use_learned: bool = True, extra: list | None = None) -> dict:
    from .probability import place_probabilities, plackett_luce_top3
    w2 = None
    if use_learned and extra and len(extra[0]) >= 12:
        w2 = learned_weights_v3()
    if not w2 and use_learned and extra:
        w2 = learned_weights_v2()
    if w2:
        strengths = [sum(wi*fi for wi, fi in zip(w2, features(e, venue_code)+list(ex)))
                     for e, ex in zip(entrants, extra)]
    else:
        strengths = [(strength_v2(e, venue_code) if use_learned else strength(e)) for e in entrants]
    places = place_probabilities(strengths)
    triples = plackett_luce_top3(strengths)
    trifecta = sorted(
        ({"combination": "-".join(str(entrants[i].frame) for i in combo),
          "probability": p} for combo, p in triples.items()),
        key=lambda x: -x["probability"])
    return {
        "model": "learned-v3 (exhibition+form, time-split validated)" if w2 else ("learned-v1 (time-split validated)" if (use_learned and learned_weights()) else "baseline-v0 (hand-weighted, uncalibrated)"),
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


_v2_cache = None
def learned_weights_v2():
    global _v2_cache
    if _v2_cache is None:
        import json
        from pathlib import Path
        p = Path(__file__).resolve().parents[2] / "data" / "model_weights_v2.json"
        try:
            _v2_cache = json.loads(p.read_text())["weights"]
        except Exception:
            _v2_cache = []
    return _v2_cache or None

def extra_features(entrants, stats, fstats, exhibition=None, wind_m=0, wave_cm=0, recent=None, vfstats=None, venue_code=None):
    """learn.pyのextraと同じ定義。stats: reg_no->[starts,wins,top2]"""
    times = exhibition or [None]*len(entrants)
    ok = [x for x in times if x]
    mean = sum(ok)/len(ok) if ok else 0
    recent = recent or {}; vfstats = vfstats or {}
    ranked = sorted(ok)
    out = []
    for e, x in zip(entrants, times):
        st = stats.get(e.reg_no, [0,0,0]); fst = fstats.get((e.reg_no, e.frame), [0,0])
        out.append([
            (st[1]+3)/(st[0]+18)-1/6,
            (st[2]+9)/(st[0]+18)-1/3,
            (fst[1]+2)/(fst[0]+12)-1/6,
            (mean-x)/0.1 if x and mean else 0.0,
            (wind_m or 0)/5.0 if e.frame == 1 else 0.0,
            (wave_cm or 0)/10.0 if e.frame == 1 else 0.0,
            (3.5-(ranked.index(x)+1))/2.5 if x else 0.0,
            -(x-ranked[0])/0.1 if x and ranked else 0.0,
            ((mean-x)/0.1 if x and mean else 0.0) if e.frame == 1 else 0.0,
            (recent.get(e.reg_no,[0.0,0.0])[0]+1)/(recent.get(e.reg_no,[0.0,0.0])[1]+6)-1/6,
            (lambda s:(s[1]+10)/(s[0]+60)-1/6)(vfstats.get((venue_code,e.frame),[0,0])),
            (1.0 if e.grade=="A1" else 0.0) if e.frame == 1 else 0.0,
        ])
    return out


_v3_cache = None
def learned_weights_v3():
    global _v3_cache
    if _v3_cache is None:
        import json
        from pathlib import Path
        p = Path(__file__).resolve().parents[2] / "data" / "model_weights_v3.json"
        try:
            _v3_cache = json.loads(p.read_text())["weights"]
        except Exception:
            _v3_cache = []
    return _v3_cache or None
