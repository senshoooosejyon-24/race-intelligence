"""Expected-value calculations. Odds are decimal payout multiples (e.g. 12.3)."""
from __future__ import annotations
from dataclasses import dataclass

@dataclass
class BetEvaluation:
    probability: float
    odds: float
    stake: int
    expected_return: float      # probability * odds * stake
    expected_profit: float      # expected_return - stake
    expected_roi: float         # expected_return / stake
    payout_if_hit: float
    profit_if_hit: float
    loss_if_miss: int
    category: str               # ◎ ○ ▲ ☆ ―

def categorize(probability: float, odds: float, ev_roi: float) -> str:
    """Transparent rule-based buckets; thresholds are tunable, not a promise."""
    if ev_roi < 0.85:
        return "―"  # 見送り: expected return too low
    if probability >= 0.20:
        return "◎"
    if probability >= 0.08:
        return "○"
    if odds >= 50:
        return "☆"
    return "▲"

def evaluate(probability: float, odds: float, stake: int = 100) -> BetEvaluation:
    if not 0.0 <= probability <= 1.0:
        raise ValueError("probability must be in [0, 1]")
    if odds <= 0 or stake <= 0:
        raise ValueError("odds and stake must be positive")
    payout = odds * stake
    exp_ret = probability * payout
    roi = exp_ret / stake
    return BetEvaluation(probability, odds, stake, exp_ret, exp_ret - stake, roi,
                         payout, payout - stake, stake,
                         categorize(probability, odds, roi))

def kelly_fraction(probability: float, odds: float, cap: float = 0.05) -> float:
    """Full Kelly for decimal odds, capped. Returns 0 when no edge."""
    b = odds - 1.0
    if b <= 0:
        return 0.0
    f = (b * probability - (1.0 - probability)) / b
    return max(0.0, min(f, cap))
