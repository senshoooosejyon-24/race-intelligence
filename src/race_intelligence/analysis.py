"""Boat-race bet selection: rank combinations by expected value, decide skip."""
from __future__ import annotations
from .ev import evaluate

def rank_by_ev(trifecta: list[dict], odds: dict[str, float],
               stake: int = 100) -> list[dict]:
    """trifecta: [{combination, probability}], odds: {combination: decimal odds}.
    Only combinations with a known odds value are ranked; missing odds are
    never invented."""
    ranked = []
    for t in trifecta:
        o = odds.get(t["combination"])
        if o is None:
            continue
        ev = evaluate(t["probability"], o, stake)
        ranked.append({"combination": t["combination"],
                       "probability": t["probability"], "odds": o,
                       "expected_roi": ev.expected_roi,
                       "expected_profit": ev.expected_profit,
                       "category": ev.category})
    return sorted(ranked, key=lambda x: -x["expected_roi"])

def race_verdict(ranked: list[dict], min_roi: float = 1.0) -> dict:
    """見送り判定: bet only if the best combination clears min_roi.
    Default 1.0 = break-even expectation; raise it to demand a margin that
    covers probability-estimation error (to be set from backtest results)."""
    if not ranked:
        return {"verdict": "―", "reason": "オッズ未入力のため判定不可"}
    best = ranked[0]
    if best["expected_roi"] < min_roi:
        return {"verdict": "―",
                "reason": f"最高期待回収率 {best['expected_roi']:.2f} が基準 {min_roi:.2f} 未満",
                "best": best}
    return {"verdict": best["category"], "reason": "基準を満たす買い目あり",
            "best": best}
